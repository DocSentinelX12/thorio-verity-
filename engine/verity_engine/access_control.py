"""Customer-owned identities, sessions, workspace grants, and audit records.

This module has no network dependency and stores all security state in the
customer's local data directory. Callers must use authorize() before protected
engine operations; browser clients never supply trusted user or workspace data.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_USERNAME = re.compile(r"^[A-Za-z0-9_.@+-]{3,80}$")
_ROLES = {"owner", "administrator", "tester", "reviewer"}
_ACTION_PERMISSIONS = {
    "health": "view",
    "list_security_audit": "view",
    "list_assurance_policies": "view",
    "get_assurance_policy": "view",
    "save_assurance_policy": "manage_assurance_policies",
    "list_agent_profiles": "view",
    "get_agent_profile": "view",
    "list_agent_profile_versions": "view",
    "save_agent_profile": "configure",
    "rotate_owner_recovery_code": "manage_users",
    "change_password": "view",
    "manage_credentials": "configure",
    "list_workspaces": "view",
    "create_workspace": "manage_workspaces",
    "open_workspace": "view",
    "validate_scenario": "view",
    "import_scenario": "configure",
    "import_workflow": "configure",
    "export_workflow": "export",
    "import_trace": "view",
    "audit_tool_usage": "view",
    "create_evidence_store": "manage_workspaces",
    "backup_evidence_store": "backup",
    "backup_installation": "backup",
    "verify_installation_backup": "view",
    "restore_installation": "restore",
    "list_evidence": "view",
    "verify_evidence": "view",
    "export_passport": "export",
    "verify_passport": "view",
    "export_report": "export",
    "discover_mcp": "configure",
    "export_suite_snapshot": "export",
    "load_suite_snapshot": "view",
    "compare_agent_versions": "view",
    "evaluate_response": "execute",
    "run_agent_workflow": "execute",
    "run_agent_suite": "execute",
    "run_agent_scenario": "execute",
    "call_mcp_tool": "execute",
}
_ROLE_PERMISSIONS = {
    "owner": {"*"},
    "administrator": {"*"},
    "tester": {"view", "configure", "execute", "export"},
    "reviewer": {"view", "export"},
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(value: datetime) -> str:
    return value.isoformat()


class AccessControlStore:
    """Local account and authorization authority for one customer installation."""

    def __init__(self, data_directory: str | Path, *, session_hours: int = 12):
        if type(session_hours) is not int or not 1 <= session_hours <= 168:
            raise ValueError("session_hours must be between 1 and 168")
        self.root = Path(data_directory).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "access-control.sqlite3"
        self.session_hours = session_hours
        try:
            os.chmod(self.root, 0o700)
        except OSError:
            pass
        with self._connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    password_salt BLOB NOT NULL,
                    password_hash BLOB NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('owner','administrator','tester','reviewer')),
                    disabled INTEGER NOT NULL DEFAULT 0 CHECK(disabled IN (0,1)),
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS workspace_grants (
                    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                    workspace_id TEXT NOT NULL,
                    PRIMARY KEY(user_id, workspace_id)
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0 CHECK(revoked IN (0,1))
                );
                CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
                CREATE TABLE IF NOT EXISTS owner_recovery (
                    user_id TEXT PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
                    code_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS login_attempts (
                    username_key TEXT NOT NULL,
                    attempted_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_login_attempts_time
                    ON login_attempts(username_key, attempted_at);
                CREATE TABLE IF NOT EXISTS security_audit (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT,
                    action TEXT NOT NULL,
                    resource_id TEXT,
                    outcome TEXT NOT NULL,
                    occurred_at TEXT NOT NULL
                );
                CREATE TRIGGER IF NOT EXISTS security_audit_no_update
                BEFORE UPDATE ON security_audit
                BEGIN
                    SELECT RAISE(ABORT, 'security audit records are append-only');
                END;
                CREATE TRIGGER IF NOT EXISTS security_audit_no_delete
                BEFORE DELETE ON security_audit
                BEGIN
                    SELECT RAISE(ABORT, 'security audit records are append-only');
                END;
            """)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _password(password: Any) -> tuple[bytes, bytes]:
        if not isinstance(password, str) or len(password) < 12 or len(password) > 1024:
            raise ValueError("password must contain between 12 and 1024 characters")
        salt = secrets.token_bytes(16)
        digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
        return salt, digest

    @staticmethod
    def _username(username: Any) -> str:
        if not isinstance(username, str) or not _USERNAME.fullmatch(username):
            raise ValueError("username must be 3 to 80 characters using letters, numbers, or . _ @ + -")
        return username

    def has_owner(self) -> bool:
        with self._connect() as db:
            return db.execute("SELECT 1 FROM users WHERE role='owner' LIMIT 1").fetchone() is not None

    def create_first_owner(self, username: str, password: str) -> dict[str, str]:
        username = self._username(username)
        salt, digest = self._password(password)
        user_id = secrets.token_hex(16)
        recovery_code = secrets.token_urlsafe(32)
        recovery_hash = hashlib.sha256(recovery_code.encode("ascii")).hexdigest()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                raise PermissionError("initial owner setup is already complete")
            db.execute(
                "INSERT INTO users(user_id,username,password_salt,password_hash,role,created_at) VALUES(?,?,?,?,?,?)",
                (user_id, username, salt, digest, "owner", _stamp(_now())),
            )
            db.execute(
                "INSERT INTO owner_recovery(user_id,code_hash,created_at) VALUES(?,?,?)",
                (user_id, recovery_hash, _stamp(_now())),
            )
            self._audit(db, user_id, "create_first_owner", None, "allowed")
        return {
            "user_id": user_id, "username": username, "role": "owner",
            "recovery_code": recovery_code,
        }

    def recover_owner(self, recovery_code: str, new_password: str) -> dict[str, Any]:
        """Recover the sole owner using a one-time customer-held offline code."""
        if not isinstance(recovery_code, str) or not 32 <= len(recovery_code) <= 256:
            raise PermissionError("owner recovery failed")
        new_salt, new_digest = self._password(new_password)
        supplied_hash = hashlib.sha256(recovery_code.encode("utf-8")).hexdigest()
        replacement_code = secrets.token_urlsafe(32)
        replacement_hash = hashlib.sha256(replacement_code.encode("ascii")).hexdigest()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """SELECT u.user_id,u.username,u.disabled,r.code_hash
                   FROM owner_recovery r JOIN users u ON u.user_id=r.user_id
                   WHERE u.role='owner'"""
            ).fetchone()
            if (
                row is None or row["disabled"]
                or not hmac.compare_digest(supplied_hash, row["code_hash"])
            ):
                self._audit(db, None, "recover_owner", None, "denied")
                db.commit()
                raise PermissionError("owner recovery failed")
            db.execute(
                "UPDATE users SET password_salt=?,password_hash=? WHERE user_id=?",
                (new_salt, new_digest, row["user_id"]),
            )
            db.execute(
                "UPDATE sessions SET revoked=1 WHERE user_id=?", (row["user_id"],)
            )
            db.execute(
                "UPDATE owner_recovery SET code_hash=?,created_at=? WHERE user_id=?",
                (replacement_hash, _stamp(_now()), row["user_id"]),
            )
            self._audit(db, row["user_id"], "recover_owner", row["user_id"], "allowed")
            principal = {
                "user_id": row["user_id"], "username": row["username"], "role": "owner"
            }
        return {"principal": principal, "recovery_code": replacement_code}

    def rotate_owner_recovery_code(self, actor_id: str) -> str:
        """Issue a new owner recovery code to an authenticated owner."""
        recovery_code = secrets.token_urlsafe(32)
        recovery_hash = hashlib.sha256(recovery_code.encode("ascii")).hexdigest()
        with self._connect() as db:
            self._require_role(db, actor_id, {"owner"})
            db.execute(
                """INSERT INTO owner_recovery(user_id,code_hash,created_at)
                   VALUES(?,?,?)
                   ON CONFLICT(user_id) DO UPDATE SET
                     code_hash=excluded.code_hash,created_at=excluded.created_at""",
                (actor_id, recovery_hash, _stamp(_now())),
            )
            self._audit(db, actor_id, "rotate_owner_recovery_code", actor_id, "allowed")
        return recovery_code

    def create_user(self, actor_id: str, username: str, password: str, role: str) -> dict[str, str]:
        username = self._username(username)
        if not isinstance(role, str) or role not in _ROLES - {"owner"}:
            raise ValueError("new accounts must use administrator, tester, or reviewer role")
        salt, digest = self._password(password)
        user_id = secrets.token_hex(16)
        with self._connect() as db:
            self._require_role(db, actor_id, {"owner", "administrator"})
            db.execute(
                "INSERT INTO users(user_id,username,password_salt,password_hash,role,created_at) VALUES(?,?,?,?,?,?)",
                (user_id, username, salt, digest, role, _stamp(_now())),
            )
            self._audit(db, actor_id, "create_user", user_id, "allowed")
        return {"user_id": user_id, "username": username, "role": role}

    def authenticate(self, username: str, password: str) -> dict[str, str]:
        username = self._username(username)
        with self._connect() as db:
            username_key = username.casefold()
            cutoff = _stamp(_now() - timedelta(minutes=15))
            db.execute("DELETE FROM login_attempts WHERE attempted_at < ?", (cutoff,))
            recent_attempts = db.execute(
                "SELECT COUNT(*) FROM login_attempts WHERE username_key=? AND attempted_at>=?",
                (username_key, cutoff),
            ).fetchone()[0]
            if recent_attempts >= 10:
                self._audit(db, None, "sign_in", None, "rate_limited")
                db.commit()
                raise PermissionError("sign-in is temporarily unavailable; try again later")
            row = db.execute(
                "SELECT user_id,username,password_salt,password_hash,role,disabled FROM users WHERE username=? COLLATE NOCASE",
                (username,),
            ).fetchone()
            # Perform a scrypt operation for unknown usernames too, reducing account enumeration timing.
            salt = row["password_salt"] if row else b"\0" * 16
            expected = row["password_hash"] if row else b"\0" * 32
            supplied = hashlib.scrypt(str(password).encode("utf-8")[:1024], salt=salt, n=2**14, r=8, p=1, dklen=32)
            valid = hmac.compare_digest(supplied, expected) and row is not None and not row["disabled"]
            self._audit(db, row["user_id"] if row else None, "sign_in", None, "allowed" if valid else "denied")
            if not valid:
                db.execute(
                    "INSERT INTO login_attempts(username_key,attempted_at) VALUES(?,?)",
                    (username_key, _stamp(_now())),
                )
                db.commit()
                raise PermissionError("sign-in failed")
            db.execute("DELETE FROM login_attempts WHERE username_key=?", (username_key,))
            return {"user_id": row["user_id"], "username": row["username"], "role": row["role"]}

    def change_password(self, user_id: str, current_password: str, new_password: str) -> None:
        """Change one customer's own password and invalidate every existing session."""
        if not isinstance(current_password, str) or not 12 <= len(current_password) <= 1024:
            raise PermissionError("current password is incorrect")
        new_salt, new_digest = self._password(new_password)
        with self._connect() as db:
            row = db.execute(
                "SELECT password_salt,password_hash,disabled FROM users WHERE user_id=?",
                (user_id,),
            ).fetchone()
            if row is None or row["disabled"]:
                raise PermissionError("account is unavailable")
            supplied = hashlib.scrypt(
                current_password.encode("utf-8"),
                salt=row["password_salt"], n=2**14, r=8, p=1, dklen=32,
            )
            if not hmac.compare_digest(supplied, row["password_hash"]):
                raise PermissionError("current password is incorrect")
            db.execute(
                "UPDATE users SET password_salt=?,password_hash=? WHERE user_id=?",
                (new_salt, new_digest, user_id),
            )
            db.execute("UPDATE sessions SET revoked=1 WHERE user_id=?", (user_id,))
            self._audit(db, user_id, "change_password", None, "allowed")

    def reset_password(self, actor_id: str, user_id: str, new_password: str) -> None:
        """Let an authenticated customer administrator reset a team member password."""
        with self._connect() as db:
            self._require_role(db, actor_id, {"owner", "administrator"})
            target = db.execute(
                "SELECT role FROM users WHERE user_id=?", (user_id,)
            ).fetchone()
            if target is None:
                raise FileNotFoundError("account was not found")
            if actor_id == user_id:
                raise PermissionError("use the self-service password change for your own account")
            if target["role"] == "owner":
                raise PermissionError("the owner account cannot be reset by a team administrator")
            new_salt, new_digest = self._password(new_password)
            db.execute(
                "UPDATE users SET password_salt=?,password_hash=? WHERE user_id=?",
                (new_salt, new_digest, user_id),
            )
            db.execute("UPDATE sessions SET revoked=1 WHERE user_id=?", (user_id,))
            self._audit(db, actor_id, "reset_team_password", user_id, "allowed")

    def create_session(self, user_id: str) -> tuple[str, str]:
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
        now = _now()
        expires = now + timedelta(hours=self.session_hours)
        with self._connect() as db:
            row = db.execute("SELECT disabled FROM users WHERE user_id=?", (user_id,)).fetchone()
            if row is None or row["disabled"]:
                raise PermissionError("account is unavailable")
            db.execute(
                "INSERT INTO sessions(token_hash,user_id,created_at,expires_at) VALUES(?,?,?,?)",
                (token_hash, user_id, _stamp(now), _stamp(expires)),
            )
            self._audit(db, user_id, "create_session", None, "allowed")
        return token, _stamp(expires)

    def resolve_session(self, token: str) -> dict[str, str]:
        if not isinstance(token, str) or not 32 <= len(token) <= 256:
            raise PermissionError("authentication required")
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        with self._connect() as db:
            row = db.execute(
                """SELECT u.user_id,u.username,u.role,s.expires_at,s.revoked,u.disabled
                   FROM sessions s JOIN users u ON u.user_id=s.user_id WHERE s.token_hash=?""",
                (token_hash,),
            ).fetchone()
            if row is None or row["revoked"] or row["disabled"] or _now() >= datetime.fromisoformat(row["expires_at"]):
                raise PermissionError("session is invalid or expired")
            return {"user_id": row["user_id"], "username": row["username"], "role": row["role"]}

    def revoke_session(self, token: str) -> None:
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        with self._connect() as db:
            row = db.execute("SELECT user_id FROM sessions WHERE token_hash=?", (token_hash,)).fetchone()
            if row:
                db.execute("UPDATE sessions SET revoked=1 WHERE token_hash=?", (token_hash,))
                self._audit(db, row["user_id"], "revoke_session", None, "allowed")

    def set_workspace_access(self, actor_id: str, user_id: str, workspace_id: str, allowed: bool) -> None:
        if not isinstance(workspace_id, str) or not re.fullmatch(r"[0-9a-f]{32}", workspace_id):
            raise ValueError("workspace identifier is invalid")
        if type(allowed) is not bool:
            raise ValueError("allowed must be a boolean")
        with self._connect() as db:
            self._require_role(db, actor_id, {"owner", "administrator"})
            if db.execute("SELECT 1 FROM users WHERE user_id=? AND disabled=0", (user_id,)).fetchone() is None:
                raise FileNotFoundError("account was not found")
            if allowed:
                db.execute("INSERT OR IGNORE INTO workspace_grants(user_id,workspace_id) VALUES(?,?)", (user_id, workspace_id))
            else:
                db.execute("DELETE FROM workspace_grants WHERE user_id=? AND workspace_id=?", (user_id, workspace_id))
            self._audit(db, actor_id, "change_workspace_access", workspace_id, "allowed")

    def list_users(self, actor_id: str) -> list[dict[str, str]]:
        with self._connect() as db:
            self._require_role(db, actor_id, {"owner", "administrator"})
            rows = db.execute(
                "SELECT user_id,username,role,disabled,created_at FROM users ORDER BY username COLLATE NOCASE"
            ).fetchall()
            self._audit(db, actor_id, "list_users", None, "allowed")
        return [
            {"user_id": row["user_id"], "username": row["username"],
             "role": row["role"], "disabled": bool(row["disabled"]),
             "created_at": row["created_at"]}
            for row in rows
        ]

    def list_accessible_workspaces(self, user_id: str) -> list[str]:
        with self._connect() as db:
            row = db.execute(
                "SELECT role,disabled FROM users WHERE user_id=?", (user_id,)
            ).fetchone()
            if row is None or row["disabled"]:
                raise PermissionError("access denied")
            if row["role"] in {"owner", "administrator"}:
                return ["*"]
            return [
                item["workspace_id"] for item in db.execute(
                    "SELECT workspace_id FROM workspace_grants WHERE user_id=? ORDER BY workspace_id",
                    (user_id,),
                ).fetchall()
            ]

    def list_workspace_access(self, actor_id: str, user_id: str) -> list[str]:
        with self._connect() as db:
            self._require_role(db, actor_id, {"owner", "administrator"})
            if db.execute("SELECT 1 FROM users WHERE user_id=?", (user_id,)).fetchone() is None:
                raise FileNotFoundError("account was not found")
            rows = db.execute(
                "SELECT workspace_id FROM workspace_grants WHERE user_id=? ORDER BY workspace_id",
                (user_id,),
            ).fetchall()
            self._audit(db, actor_id, "list_workspace_access", user_id, "allowed")
        return [row["workspace_id"] for row in rows]

    def disable_user(self, actor_id: str, user_id: str, disabled: bool = True) -> None:
        if type(disabled) is not bool:
            raise ValueError("disabled must be a boolean")
        with self._connect() as db:
            self._require_role(db, actor_id, {"owner", "administrator"})
            target = db.execute(
                "SELECT role FROM users WHERE user_id=?", (user_id,)
            ).fetchone()
            if target is None:
                raise FileNotFoundError("account was not found")
            if target["role"] == "owner":
                raise PermissionError("the owner account cannot be disabled")
            db.execute("UPDATE users SET disabled=? WHERE user_id=?", (int(disabled), user_id))
            if disabled:
                db.execute("UPDATE sessions SET revoked=1 WHERE user_id=?", (user_id,))
            self._audit(db, actor_id, "disable_user" if disabled else "enable_user", user_id, "allowed")

    def authorize(self, principal: dict[str, str], action: str, workspace_id: str | None = None) -> None:
        permission = _ACTION_PERMISSIONS.get(action)
        if permission is None:
            raise PermissionError("action is not authorized")
        user_id = principal.get("user_id")
        with self._connect() as db:
            row = db.execute("SELECT role,disabled FROM users WHERE user_id=?", (user_id,)).fetchone()
            if row is None or row["disabled"]:
                raise PermissionError("access denied")
            role = row["role"]
            role_ok = "*" in _ROLE_PERMISSIONS[role] or permission in _ROLE_PERMISSIONS[role]
            workspace_ok = role in {"owner", "administrator"}
            if workspace_id is not None:
                workspace_ok = workspace_ok or db.execute(
                    "SELECT 1 FROM workspace_grants WHERE user_id=? AND workspace_id=?",
                    (user_id, workspace_id),
                ).fetchone() is not None
            elif role not in {"owner", "administrator"}:
                workspace_ok = action in {"health", "list_workspaces", "change_password"}
            allowed = role_ok and workspace_ok
            self._audit(db, user_id, action, workspace_id, "allowed" if allowed else "denied")
            if not allowed:
                raise PermissionError("access denied")

    def list_security_audit(self, actor_id: str, limit: int = 200) -> list[dict[str, Any]]:
        """Return a bounded, secret-free security history to customer administrators."""
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("audit limit must be between 1 and 500")
        with self._connect() as db:
            self._require_role(db, actor_id, {"owner", "administrator"})
            rows = db.execute(
                """SELECT a.event_id, u.username, a.action, a.resource_id,
                          a.outcome, a.occurred_at
                   FROM security_audit a
                   LEFT JOIN users u ON u.user_id=a.user_id
                   ORDER BY a.event_id DESC LIMIT ?""",
                (limit,),
            ).fetchall()
            self._audit(db, actor_id, "view_security_audit", None, "allowed")
        return [
            {"event_id": row["event_id"], "username": row["username"] or "system",
             "action": row["action"], "resource_id": row["resource_id"],
             "outcome": row["outcome"], "occurred_at": row["occurred_at"]}
            for row in rows
        ]

    @staticmethod
    def _require_role(db: sqlite3.Connection, user_id: str, roles: set[str]) -> None:
        row = db.execute("SELECT role,disabled FROM users WHERE user_id=?", (user_id,)).fetchone()
        if row is None or row["disabled"] or row["role"] not in roles:
            raise PermissionError("administrator permission required")

    @staticmethod
    def _audit(db: sqlite3.Connection, user_id: str | None, action: str, resource_id: str | None, outcome: str) -> None:
        db.execute(
            "INSERT INTO security_audit(user_id,action,resource_id,outcome,occurred_at) VALUES(?,?,?,?,?)",
            (user_id, action, resource_id, outcome, _stamp(_now())),
        )
