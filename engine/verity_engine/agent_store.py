"""Customer-local, immutable versioned registry for independent agent profiles."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .agent_profiles import AgentProfile

_CREDENTIAL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_FINGERPRINT = re.compile(r"^[0-9a-f]{64}$")
_ALLOWED_FIELDS = {
    "agent_id", "display_name", "version", "adapter_type",
    "provider", "base_url", "model", "credential_id",
    "configuration_fingerprint",
}


class AgentProfileStore:
    """Store independent agent identities and immutable config versions in one workspace DB.

    Credentials are never stored here. A profile may retain only an opaque
    operating-system-vault credential identifier supplied by the customer.
    """

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path).expanduser().resolve()
        if not self.database_path.is_file():
            raise FileNotFoundError("the selected customer evidence database does not exist")
        with self._connect() as database:
            database.execute(
                """
                CREATE TABLE IF NOT EXISTS agent_profile_versions (
                    agent_id TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    version TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    adapter_type TEXT NOT NULL,
                    provider TEXT,
                    base_url TEXT,
                    model TEXT,
                    credential_id TEXT,
                    configuration_fingerprint TEXT,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (agent_id, revision),
                    UNIQUE (agent_id, version)
                )
                """
            )
            database.execute(
                "CREATE INDEX IF NOT EXISTS idx_agent_profile_latest "
                "ON agent_profile_versions(agent_id, revision DESC)"
            )

    @contextmanager
    def _connect(self):
        database = sqlite3.connect(self.database_path, timeout=10)
        database.row_factory = sqlite3.Row
        try:
            yield database
            database.commit()
        except BaseException:
            database.rollback()
            raise
        finally:
            database.close()

    @staticmethod
    def _optional_text(value: Any, field: str, limit: int) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError(f"{field} must be text")
        value = value.strip()
        if not value or len(value) > limit or any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError(f"{field} must be non-empty text of at most {limit} characters")
        return value

    @classmethod
    def _validate(cls, profile: Any) -> dict[str, Any]:
        if not isinstance(profile, dict):
            raise ValueError("agent profile must be an object")
        unknown = set(profile) - _ALLOWED_FIELDS
        if unknown:
            raise ValueError("agent profile contains unsupported fields")
        identity = AgentProfile(
            agent_id=profile.get("agent_id"),
            display_name=profile.get("display_name"),
            version=profile.get("version"),
            adapter_type=profile.get("adapter_type"),
        )
        provider = cls._optional_text(profile.get("provider"), "provider", 120)
        base_url = cls._optional_text(profile.get("base_url"), "base_url", 2048)
        model = cls._optional_text(profile.get("model"), "model", 160)
        credential_id = cls._optional_text(profile.get("credential_id"), "credential_id", 128)
        if credential_id is not None and not _CREDENTIAL_ID.fullmatch(credential_id):
            raise ValueError("credential_id contains unsupported characters")
        fingerprint = profile.get("configuration_fingerprint")
        if fingerprint is not None and (
            not isinstance(fingerprint, str) or not _FINGERPRINT.fullmatch(fingerprint)
        ):
            raise ValueError("configuration_fingerprint must be a lowercase SHA-256 hex digest")
        return {
            **identity.to_dict(),
            "provider": provider,
            "base_url": base_url,
            "model": model,
            "credential_id": credential_id,
            "configuration_fingerprint": fingerprint,
        }

    @staticmethod
    def _row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "agent_id": row["agent_id"],
            "revision": row["revision"],
            "version": row["version"],
            "display_name": row["display_name"],
            "adapter_type": row["adapter_type"],
            "provider": row["provider"],
            "base_url": row["base_url"],
            "model": row["model"],
            "credential_id": row["credential_id"],
            "configuration_fingerprint": row["configuration_fingerprint"],
            "created_at": row["created_at"],
        }

    def save_profile(self, profile: Any) -> dict[str, Any]:
        values = self._validate(profile)
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as database:
            database.execute("BEGIN IMMEDIATE")
            current = database.execute(
                "SELECT COALESCE(MAX(revision), 0) FROM agent_profile_versions WHERE agent_id = ?",
                (values["agent_id"],),
            ).fetchone()[0]
            try:
                database.execute(
                    """
                    INSERT INTO agent_profile_versions (
                        agent_id, revision, version, display_name, adapter_type,
                        provider, base_url, model, credential_id,
                        configuration_fingerprint, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        values["agent_id"], current + 1, values["version"],
                        values["display_name"], values["adapter_type"],
                        values["provider"], values["base_url"], values["model"],
                        values["credential_id"], values["configuration_fingerprint"], now,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise FileExistsError(
                    "this agent version already exists and cannot be overwritten"
                ) from exc
            row = database.execute(
                "SELECT * FROM agent_profile_versions WHERE agent_id = ? AND revision = ?",
                (values["agent_id"], current + 1),
            ).fetchone()
        return self._row(row)

    def list_profiles(self) -> list[dict[str, Any]]:
        with self._connect() as database:
            rows = database.execute(
                """
                SELECT p.*,
                    (SELECT COUNT(*) FROM agent_profile_versions v
                     WHERE v.agent_id = p.agent_id) AS version_count
                FROM agent_profile_versions p
                WHERE p.revision = (
                    SELECT MAX(latest.revision) FROM agent_profile_versions latest
                    WHERE latest.agent_id = p.agent_id
                )
                ORDER BY p.display_name COLLATE NOCASE, p.agent_id
                """
            ).fetchall()
        return [{**self._row(row), "version_count": row["version_count"]} for row in rows]

    def get_profile(self, agent_id: Any, version: Any = None) -> dict[str, Any]:
        if not isinstance(agent_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", agent_id):
            raise ValueError("agent_id is invalid")
        with self._connect() as database:
            if version is None:
                row = database.execute(
                    "SELECT * FROM agent_profile_versions WHERE agent_id = ? ORDER BY revision DESC LIMIT 1",
                    (agent_id,),
                ).fetchone()
            else:
                if not isinstance(version, str) or not version.strip() or len(version) > 80:
                    raise ValueError("version must be non-empty text of at most 80 characters")
                row = database.execute(
                    "SELECT * FROM agent_profile_versions WHERE agent_id = ? AND version = ?",
                    (agent_id, version),
                ).fetchone()
        if row is None:
            raise FileNotFoundError("the requested agent profile version was not found")
        return self._row(row)

    def list_versions(self, agent_id: Any) -> list[dict[str, Any]]:
        if not isinstance(agent_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", agent_id):
            raise ValueError("agent_id is invalid")
        with self._connect() as database:
            rows = database.execute(
                "SELECT * FROM agent_profile_versions WHERE agent_id = ? ORDER BY revision DESC",
                (agent_id,),
            ).fetchall()
        return [self._row(row) for row in rows]
