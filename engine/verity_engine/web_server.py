"""Customer-controlled browser host for the shared Thorio Verity engine.

Loopback mode is local HTTP. Network mode requires customer-managed HTTPS,
an initialized customer owner account, and the same customer-local authorization.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import ipaddress
import json
import os
import secrets
import sqlite3
import tempfile
import shutil
import re
import ssl
import stat
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from . import __version__
from .bridge import dispatch
from .access_control import AccessControlStore
from .workspace_store import WorkspaceStore

_MAX_REQUEST_BYTES = 8 * 1024 * 1024
_MAX_UPLOAD_BYTES = 5 * 1024 * 1024
_MAX_DOWNLOAD_BYTES = 5 * 1024 * 1024
_MAX_INSTALLATION_BACKUP_DOWNLOAD_BYTES = 256 * 1024 * 1024
_MAX_BACKUP_UPLOAD_BYTES = 2 * 1024 * 1024 * 1024
_STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
}
_DOWNLOAD_ACTIONS = {
    "backup_evidence_store": "backup_path",
    "backup_installation": "backup_path",
    "export_passport": "path",
    "export_report": "report_path",
    "export_suite_snapshot": "snapshot_path",
    "export_workflow": "workflow_path",
}
_DATABASE_ACTIONS = {
    "list_evidence",
    "verify_evidence",
    "backup_evidence_store",
    "export_passport",
    "export_report",
    "evaluate_response",
    "run_agent_scenario",
    "run_agent_suite",
    "run_agent_workflow",
    "list_assurance_policies",
    "get_assurance_policy",
    "save_assurance_policy",
    "list_agent_profiles",
    "get_agent_profile",
    "list_agent_profile_versions",
    "save_agent_profile",
    "call_mcp_tool",
}


def default_data_directory() -> Path:
    """Return a stable per-user data directory without a hosted dependency."""
    if os.name == "nt":
        root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    elif sys_platform() == "darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return root / "Thorio Verity"


def sys_platform() -> str:
    import sys
    return sys.platform


def _safe_filename(value: Any, fallback: str) -> str:
    if not isinstance(value, str) or not value.strip():
        return fallback
    name = Path(value.replace("\\", "/")).name
    allowed = "".join(char for char in name if char.isalnum() or char in "._- ")
    return allowed[:120] or fallback


def _decode_upload(value: Any) -> tuple[str, bytes]:
    if not isinstance(value, dict):
        raise ValueError("Browser file upload is missing.")
    filename = _safe_filename(value.get("name"), "upload.json")
    encoded = value.get("content_base64")
    if not isinstance(encoded, str) or len(encoded) > ((_MAX_UPLOAD_BYTES + 2) // 3) * 4 + 8:
        raise ValueError("Browser file upload exceeds the 5 MiB limit.")
    try:
        content = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Browser file upload is not valid base64 data.") from exc
    if not content or len(content) > _MAX_UPLOAD_BYTES:
        raise ValueError("Browser file upload must be between 1 byte and 5 MiB.")
    return filename, content


def _browser_request(
    request: Any,
    work_directory: Path,
    data_directory: Path,
    default_database_path: Path,
) -> tuple[dict[str, Any], Path | None, str | None]:
    """Translate browser file transfers into the existing bridge path contract."""
    if not isinstance(request, dict):
        raise ValueError("request must be a JSON object")
    payload = dict(request)
    upload = payload.pop("browser_upload", None)
    download_name = payload.pop("browser_download_name", None)
    action = payload.get("action")
    if "path" in payload and upload is None:
        raise ValueError("Browser file reads must use the supported file upload control.")
    if "backup_path" in payload and upload is None:
        raise ValueError("Browser installation backups must use the supported backup upload control.")
    if "output_path" in payload and download_name is None:
        raise ValueError("Browser file exports must use the supported download control.")
    if action == "create_evidence_store":
        payload["database_path"] = str(default_database_path)

    for database_field in ("database_path", "evidence_database_path"):
        if payload.get(database_field) == "browser-default":
            payload[database_field] = str(default_database_path)

    if upload is not None:
        filename, content = _decode_upload(upload)
        suffix = Path(filename).suffix.lower()
        if suffix not in {".json", ".sqlite", ".sqlite3", ".db"}:
            raise ValueError("Choose a JSON or SQLite file supported by this action.")
        database_field = (
            "database_path" if "database_path" in payload
            else "evidence_database_path" if "evidence_database_path" in payload
            else None
        )
        if action in _DATABASE_ACTIONS and database_field is None:
            raise ValueError("The evidence database upload is not attached to a database action.")
        if database_field is not None and payload[database_field] == "browser-upload":
            imports = data_directory / "imports"
            imports.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256(content).hexdigest()
            database_path = imports / f"imported-{digest[:24]}.sqlite3"
            if not database_path.exists():
                temporary = database_path.with_suffix(".tmp")
                temporary.write_bytes(content)
                os.replace(temporary, database_path)
                try:
                    with sqlite3.connect(f"file:{database_path}?mode=ro", uri=True) as database:
                        check = database.execute("PRAGMA quick_check").fetchone()
                        if not check or check[0] != "ok":
                            raise ValueError("The selected SQLite evidence file failed its integrity check.")
                except ValueError:
                    database_path.unlink(missing_ok=True)
                    raise
                except sqlite3.Error as exc:
                    database_path.unlink(missing_ok=True)
                    raise ValueError("The selected file is not a readable SQLite database.") from exc
            payload[database_field] = str(database_path)
        else:
            uploaded_path = work_directory / f"upload{suffix}"
            uploaded_path.write_bytes(content)
            path_field = "path" if "path" in payload else "database_path"
            payload[path_field] = str(uploaded_path)

    download_path: Path | None = None
    if download_name is not None:
        if action not in _DOWNLOAD_ACTIONS:
            raise ValueError("This action does not support a browser file download.")
        safe_name = _safe_filename(download_name, "thorio-verity-export.json")
        download_path = work_directory / safe_name
        payload["output_path"] = str(download_path)

    return payload, download_path, (safe_name if download_path else None)


def create_handler(
    *,
    ui_directory: Path,
    data_directory: Path,
    session_token: str,
    host: str,
    port: int,
    database_path: Path,
    public_host: str | None = None,
    secure_transport: bool = False,
):
    access_store = AccessControlStore(data_directory)
    expected_host = public_host or host
    scheme = "https" if secure_transport else "http"

    class Handler(BaseHTTPRequestHandler):
        server_version = "ThorioVerity/0.3"
        sys_version = ""

        def log_message(self, _format: str, *_args: Any) -> None:
            # Request bodies and local paths must never enter ordinary logs.
            return

        def _security_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")
            if secure_transport:
                self.send_header("Strict-Transport-Security", "max-age=31536000")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self'; "
                "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
                "base-uri 'self'; form-action 'self'",
            )

        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self._security_headers()
            self.end_headers()
            self.wfile.write(body)

        def _expected_authority(self) -> str:
            actual_port = self.server.server_port
            default_port = 443 if secure_transport else 80
            return expected_host if actual_port == default_port else f"{expected_host}:{actual_port}"

        def _host_allowed(self) -> bool:
            authority = self._expected_authority()
            allowed_hosts = {authority}
            if not secure_transport and expected_host == "127.0.0.1":
                local_authority = "localhost" if self.server.server_port == 80 else f"localhost:{self.server.server_port}"
                allowed_hosts.add(local_authority)
            return self.headers.get("Host", "") in allowed_hosts

        def _origin_allowed(self) -> bool:
            authority = self._expected_authority()
            allowed_origins = {f"{scheme}://{authority}"}
            if not secure_transport and expected_host == "127.0.0.1":
                local_authority = "localhost" if self.server.server_port == 80 else f"localhost:{self.server.server_port}"
                allowed_origins.add(f"http://{local_authority}")
            return self.headers.get("Origin", "") in allowed_origins

        def do_GET(self) -> None:
            if not self._host_allowed():
                self._send(403, b"Forbidden", "text/plain; charset=utf-8")
                return
            target = urlsplit(self.path).path
            if target == "/api/auth/status":
                status = {
                    "setup_required": not access_store.has_owner(),
                    "authentication": "customer-local",
                    "remote_access": secure_transport,
                }
                self._send(200, json.dumps(status).encode("utf-8"), "application/json; charset=utf-8")
                return
            if target == "/api/auth/users":
                try:
                    actor = access_store.resolve_session(self.headers.get("X-Thorio-Account", ""))
                    users = access_store.list_users(actor["user_id"])
                    self._send(200, json.dumps({"ok": True, "users": users}).encode("utf-8"),
                               "application/json; charset=utf-8")
                except PermissionError:
                    self._send(403, b'{"ok":false,"error":{"code":"permission_denied"}}',
                               "application/json; charset=utf-8")
                return
            if target == "/api/auth/workspace-access":
                try:
                    actor = access_store.resolve_session(self.headers.get("X-Thorio-Account", ""))
                    user_id = parse_qs(urlsplit(self.path).query).get("user_id", [""])[0]
                    grants = access_store.list_workspace_access(actor["user_id"], user_id)
                    self._send(200, json.dumps({"ok": True, "workspace_ids": grants}).encode("utf-8"),
                               "application/json; charset=utf-8")
                except PermissionError:
                    self._send(403, b'{"ok":false,"error":{"code":"permission_denied"}}',
                               "application/json; charset=utf-8")
                return
            entry = _STATIC_FILES.get(target)
            if entry is None:
                self._send(404, b"Not found", "text/plain; charset=utf-8")
                return
            filename, content_type = entry
            try:
                content = (ui_directory / filename).read_bytes()
            except OSError:
                self._send(503, b"Thorio Verity interface files are unavailable.", "text/plain; charset=utf-8")
                return
            if filename == "index.html":
                marker = b"</head>"
                injected = (
                    b'<meta name="thorio-local-session" content="'
                    + session_token.encode("ascii")
                    + b'"></head>'
                )
                if marker not in content:
                    self._send(500, b"Browser session initialization failed.", "text/plain; charset=utf-8")
                    return
                content = content.replace(marker, injected, 1)
            self._send(200, content, content_type)

        def do_POST(self) -> None:
            target = urlsplit(self.path).path
            if target not in {"/api/engine", "/api/auth/setup", "/api/auth/login", "/api/auth/recover-owner", "/api/auth/owner-recovery-code", "/api/auth/logout", "/api/auth/users", "/api/auth/workspace-access", "/api/auth/disable-user", "/api/auth/change-password", "/api/auth/reset-password", "/api/backup/restore", "/api/backup/verify"}:
                self._send(404, b"Not found", "text/plain; charset=utf-8")
                return
            if not self._host_allowed():
                self._send(403, b"Forbidden", "text/plain; charset=utf-8")
                return
            if (
                not self._origin_allowed()
                or self.headers.get("X-Thorio-Session", "") != session_token
                or self.headers.get("X-Thorio-Request", "") != "same-origin"
            ):
                self._send(403, b"Browser session validation failed.", "text/plain; charset=utf-8")
                return
            if target in {"/api/backup/restore", "/api/backup/verify"}:
                if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/octet-stream":
                    self._send(415, b"Installation backup transfer must use application/octet-stream.", "text/plain; charset=utf-8")
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if length < 1 or length > _MAX_BACKUP_UPLOAD_BYTES:
                        raise ValueError("Installation backup upload is outside the supported size range.")
                    encoded_passphrase = self.headers.get("X-Thorio-Backup-Passphrase", "")
                    if not encoded_passphrase or len(encoded_passphrase) > 8192:
                        raise ValueError("Backup passphrase is missing or too long.")
                    raw_passphrase = base64.urlsafe_b64decode(
                        encoded_passphrase + "=" * (-len(encoded_passphrase) % 4)
                    )
                    passphrase = raw_passphrase.decode("utf-8")
                    action = "restore_installation" if target.endswith("/restore") else "verify_installation_backup"
                    principal = access_store.resolve_session(self.headers.get("X-Thorio-Account", ""))
                    access_store.authorize(principal, action, None)
                    with tempfile.TemporaryDirectory(prefix="verity-backup-upload-") as temporary:
                        backup_path = Path(temporary) / "customer-installation.veritybackup"
                        remaining = length
                        with backup_path.open("xb") as output:
                            while remaining:
                                chunk = self.rfile.read(min(1024 * 1024, remaining))
                                if not chunk:
                                    raise ValueError("Installation backup upload ended before the file was complete.")
                                output.write(chunk)
                                remaining -= len(chunk)
                        result = dispatch({
                            "id": "browser-installation-" + action,
                            "action": action,
                            "backup_path": str(backup_path),
                            "passphrase": passphrase,
                        }, principal=principal, access_store=access_store, data_directory=data_directory)
                    encoded = json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
                    self._send(200, encoded, "application/json; charset=utf-8")
                except PermissionError:
                    self._send(403, b"Customer administrator authorization is required.", "text/plain; charset=utf-8")
                except (ValueError, OSError, UnicodeDecodeError, binascii.Error) as exc:
                    self._send(400, str(exc).encode("utf-8", errors="replace"), "text/plain; charset=utf-8")
                except Exception:
                    self._send(500, b"The local installation backup operation could not be completed.", "text/plain; charset=utf-8")
                return
            if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
                self._send(415, b"Content-Type must be application/json.", "text/plain; charset=utf-8")
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if length < 1 or length > _MAX_REQUEST_BYTES:
                self._send(413, b"Request must be between 1 byte and 8 MiB.", "text/plain; charset=utf-8")
                return
            try:
                request = json.loads(self.rfile.read(length).decode("utf-8"))
                if not isinstance(request, dict):
                    raise ValueError("request must be a JSON object")
                if target.startswith("/api/auth/"):
                    if target == "/api/auth/setup":
                        owner = access_store.create_first_owner(request.get("username"), request.get("password"))
                        principal = access_store.authenticate(request.get("username"), request.get("password"))
                        account_token, expires_at = access_store.create_session(principal["user_id"])
                        response = {"ok": True, "owner": owner, "principal": principal,
                                    "account_session": account_token, "expires_at": expires_at}
                    elif target == "/api/auth/login":
                        principal = access_store.authenticate(request.get("username"), request.get("password"))
                        account_token, expires_at = access_store.create_session(principal["user_id"])
                        response = {"ok": True, "principal": principal,
                                    "account_session": account_token, "expires_at": expires_at}
                    elif target == "/api/auth/recover-owner":
                        recovered = access_store.recover_owner(
                            request.get("recovery_code"), request.get("new_password")
                        )
                        principal = recovered["principal"]
                        account_token, expires_at = access_store.create_session(principal["user_id"])
                        response = {
                            "ok": True, "principal": principal,
                            "account_session": account_token, "expires_at": expires_at,
                            "recovery_code": recovered["recovery_code"],
                        }
                    elif target == "/api/auth/owner-recovery-code":
                        actor = access_store.resolve_session(
                            self.headers.get("X-Thorio-Account", "")
                        )
                        if actor["role"] != "owner":
                            self._send(
                                403, b'{"ok":false,"error":{"code":"permission_denied"}}',
                                "application/json; charset=utf-8",
                            )
                            return
                        recovery_code = access_store.rotate_owner_recovery_code(actor["user_id"])
                        response = {"ok": True, "recovery_code": recovery_code}
                    elif target == "/api/auth/users":
                        actor = access_store.resolve_session(self.headers.get("X-Thorio-Account", ""))
                        user = access_store.create_user(
                            actor["user_id"], request.get("username"),
                            request.get("password"), request.get("role"),
                        )
                        response = {"ok": True, "user": user}
                    elif target == "/api/auth/workspace-access":
                        actor = access_store.resolve_session(self.headers.get("X-Thorio-Account", ""))
                        access_store.set_workspace_access(
                            actor["user_id"], request.get("user_id"),
                            request.get("workspace_id"), request.get("allowed"),
                        )
                        response = {"ok": True, "updated": True}
                    elif target == "/api/auth/disable-user":
                        actor = access_store.resolve_session(self.headers.get("X-Thorio-Account", ""))
                        access_store.disable_user(
                            actor["user_id"], request.get("user_id"),
                            request.get("disabled", True),
                        )
                        response = {"ok": True, "updated": True}
                    elif target == "/api/auth/change-password":
                        actor = access_store.resolve_session(self.headers.get("X-Thorio-Account", ""))
                        access_store.change_password(
                            actor["user_id"], request.get("current_password"),
                            request.get("new_password"),
                        )
                        account_token, expires_at = access_store.create_session(actor["user_id"])
                        response = {
                            "ok": True, "account_session": account_token,
                            "expires_at": expires_at,
                        }
                    elif target == "/api/auth/reset-password":
                        try:
                            actor = access_store.resolve_session(
                                self.headers.get("X-Thorio-Account", "")
                            )
                            if actor["role"] not in {"owner", "administrator"}:
                                self._send(
                                    403, b'{"ok":false,"error":{"code":"permission_denied"}}',
                                    "application/json; charset=utf-8",
                                )
                                return
                            access_store.reset_password(
                                actor["user_id"], request.get("user_id"),
                                request.get("new_password"),
                            )
                        except PermissionError:
                            self._send(
                                403, b'{"ok":false,"error":{"code":"permission_denied"}}',
                                "application/json; charset=utf-8",
                            )
                            return
                        response = {"ok": True, "updated": True}
                    else:
                        account_token = self.headers.get("X-Thorio-Account", "")
                        if account_token:
                            access_store.revoke_session(account_token)
                        response = {"ok": True, "signed_out": True}
                    self._send(200, json.dumps(response, ensure_ascii=False).encode("utf-8"),
                               "application/json; charset=utf-8")
                    return

                action = request.get("action")
                if not access_store.has_owner():
                    if action != "health":
                        raise PermissionError("Set up the customer administrator account before using the browser engine.")
                    principal = None
                    workspace_id = None
                else:
                    account_token = self.headers.get("X-Thorio-Account", "")
                    principal = access_store.resolve_session(account_token)
                    workspace_id = request.get("workspace_id")
                    if workspace_id is not None and (
                        not isinstance(workspace_id, str) or len(workspace_id) != 32
                    ):
                        raise PermissionError("access denied")
                    access_store.authorize(principal, action, workspace_id)
                    upload = request.get("browser_upload")
                    if (
                        isinstance(upload, dict)
                        and Path(str(upload.get("name", ""))).suffix.lower() in {".sqlite", ".sqlite3", ".db"}
                        and principal["role"] not in {"owner", "administrator"}
                    ):
                        raise PermissionError("Only a customer administrator may import an evidence database.")

                with tempfile.TemporaryDirectory(prefix="verity-browser-") as temporary:
                    work_directory = Path(temporary)
                    prepared, download_path, download_name = _browser_request(
                        request, work_directory, data_directory, database_path
                    )
                    if action != "open_workspace":
                        prepared.pop("workspace_id", None)
                    if principal is not None:
                        selected_database = database_path
                        if action == "list_workspaces":
                            response = dispatch(prepared, principal=principal,
                                                access_store=access_store, data_directory=data_directory)
                            if response.get("ok") and principal["role"] not in {"owner", "administrator"}:
                                allowed_ids = set(access_store.list_accessible_workspaces(principal["user_id"]))
                                response["result"]["workspaces"] = [
                                    item for item in response["result"]["workspaces"]
                                    if item["workspace_id"] in allowed_ids
                                ]
                        else:
                            if workspace_id is not None:
                                selected = WorkspaceStore(data_directory).open_workspace(workspace_id)
                                selected_database = Path(selected["database_path"])
                            else:
                                if principal["role"] not in {"owner", "administrator"}:
                                    raise PermissionError("access denied")
                                uploaded = request.get("browser_upload")
                                imported = prepared.get("database_path") or prepared.get("evidence_database_path")
                                if isinstance(uploaded, dict) and isinstance(imported, str) and str(data_directory / "imports") in imported:
                                    selected_database = Path(imported).resolve()
                                else:
                                    selected_database = database_path
                            for field in ("database_path", "evidence_database_path"):
                                if field in prepared and action in _DATABASE_ACTIONS:
                                    prepared[field] = str(selected_database)
                            response = dispatch(
                                prepared, principal=principal,
                                access_store=access_store, workspace_id=workspace_id,
                                data_directory=data_directory,
                            )
                    else:
                        response = dispatch(prepared, data_directory=data_directory)
                    if response.get("ok") and (action in _DATABASE_ACTIONS or "database_path" in prepared or "evidence_database_path" in prepared):
                        response["browser_database_path"] = str(
                            selected_database if principal is not None else database_path
                        )
                    if response.get("ok") and action == "health":
                        response["result"]["database_path"] = str(database_path)
                        response["result"]["version"] = __version__
                        response["result"]["transport"] = (
                            "customer-hosted-https" if secure_transport else "loopback-browser-http"
                        )
                        response["result"]["remote_access"] = secure_transport
                        response["result"]["network_listener"] = True
                    if response.get("ok") and download_path is not None and action == "backup_installation":
                        if not download_path.is_file():
                            raise RuntimeError("The engine did not create the requested installation backup.")
                        size = download_path.stat().st_size
                        if size > _MAX_INSTALLATION_BACKUP_DOWNLOAD_BYTES:
                            raise ValueError("The browser installation backup download exceeds 256 MiB. Use the installed desktop app for this larger backup.")
                        self.send_response(200)
                        self.send_header("Content-Type", "application/octet-stream")
                        self.send_header("Content-Disposition", 'attachment; filename="' + download_name.replace('"', "") + '"')
                        self.send_header("Content-Length", str(size))
                        self.send_header("X-Verity-Workspace-Count", str(response["result"].get("workspace_count", 0)))
                        self.send_header("X-Verity-Database-Count", str(response["result"].get("database_count", 0)))
                        self.send_header("Cache-Control", "no-store")
                        self.end_headers()
                        with download_path.open("rb") as backup_file:
                            shutil.copyfileobj(backup_file, self.wfile, 1024 * 1024)
                        return
                    if response.get("ok") and download_path is not None:
                        if not download_path.is_file():
                            raise RuntimeError("The engine did not create the requested download.")
                        data = download_path.read_bytes()
                        if len(data) > _MAX_DOWNLOAD_BYTES:
                            raise ValueError("The requested download exceeds the 5 MiB browser limit.")
                        response["download"] = {
                            "filename": download_name,
                            "content_base64": base64.b64encode(data).decode("ascii"),
                        }
                        for key in ("backup_path", "path", "report_path", "snapshot_path", "workflow_path"):
                            if key in response.get("result", {}):
                                response["result"][key] = download_name
            except (UnicodeDecodeError, json.JSONDecodeError):
                response = {"id": None, "ok": False, "error": {"code": "invalid_json", "message": "Request must be valid UTF-8 JSON."}}
            except PermissionError:
                response = {"id": None, "ok": False, "error": {"code": "permission_denied", "message": "Authentication or workspace permission denied."}}
            except (ValueError, OSError, RuntimeError) as exc:
                response = {"id": None, "ok": False, "error": {"code": "browser_request_failed", "message": str(exc)}}
            except Exception:
                response = {"id": None, "ok": False, "error": {"code": "internal_error", "message": "The local browser service could not complete the request."}}
            encoded = json.dumps(response, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
            if len(encoded) > _MAX_REQUEST_BYTES:
                encoded = json.dumps({
                    "id": response.get("id"),
                    "ok": False,
                    "error": {"code": "response_too_large", "message": "The browser response exceeded the 8 MiB limit."},
                }).encode("utf-8")
            self._send(200, encoded, "application/json; charset=utf-8")

    return Handler


def _deployment_settings(
    host: str,
    tls_cert: Path | None,
    tls_key: Path | None,
    public_host: str | None,
) -> tuple[bool, str, ssl.SSLContext | None]:
    """Validate the listener boundary before opening a customer network socket."""
    try:
        address = ipaddress.ip_address(host)
    except ValueError as exc:
        raise ValueError("host must be an IPv4 address such as 127.0.0.1 or 0.0.0.0") from exc
    if address.version != 4:
        raise ValueError("Use an IPv4 bind address for this release.")
    local_mode = address.is_loopback and host == "127.0.0.1"

    if tls_cert is None and tls_key is None:
        if not local_mode or public_host is not None:
            raise ValueError("Customer-hosted network access requires HTTPS with both --tls-cert and --tls-key.")
        return False, "127.0.0.1", None
    if tls_cert is None or tls_key is None:
        raise ValueError("Both --tls-cert and --tls-key are required for HTTPS.")

    display_host = public_host or ("127.0.0.1" if local_mode else "")
    labels = display_host.split(".") if isinstance(display_host, str) else []
    valid_hostname = bool(labels) and all(
        re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
        for label in labels
    )
    if not display_host or len(display_host) > 253 or not valid_hostname:
        raise ValueError("Set --public-host to the exact DNS name or IPv4 address customers will use.")
    for path, label in ((tls_cert, "TLS certificate"), (tls_key, "TLS private key")):
        if not path.is_file():
            raise ValueError(f"The configured {label.lower()} file does not exist.")
    if os.name != "nt":
        key_mode = stat.S_IMODE(tls_key.stat().st_mode)
        if key_mode & 0o077:
            raise ValueError("The TLS private key must not be accessible by group or other users; set its permissions to mode 600.")

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(certfile=str(tls_cert), keyfile=str(tls_key))
    return True, display_host, context


def serve(
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    data_directory: Path | None = None,
    database_path: Path | None = None,
    tls_cert: Path | None = None,
    tls_key: Path | None = None,
    public_host: str | None = None,
) -> None:
    if not 1 <= port <= 65535:
        raise ValueError("port must be between 1 and 65535")
    secure_transport, display_host, tls_context = _deployment_settings(
        host, tls_cert, tls_key, public_host
    )

    import sys
    bundle_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    ui_directory = bundle_root / "apps" / "desktop" / "ui"
    if not (ui_directory / "index.html").is_file():
        raise FileNotFoundError("The shared Thorio Verity browser interface was not found.")
    storage = (data_directory or default_data_directory()).expanduser().resolve()
    storage.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(storage, 0o700)
    except OSError:
        pass
    if secure_transport and not AccessControlStore(storage).has_owner():
        raise ValueError(
            "Before enabling customer-hosted access, create the first owner account while bound to 127.0.0.1. "
            "Then restart with HTTPS using the same --data-directory."
        )
    active_database = (database_path or (storage / "evidence.sqlite3")).expanduser()
    if not active_database.is_absolute():
        raise ValueError("database_path must be an absolute local path")
    active_database = active_database.resolve()
    active_database.parent.mkdir(parents=True, exist_ok=True)
    if active_database.exists():
        try:
            os.chmod(active_database, 0o600)
        except OSError:
            pass

    token = secrets.token_urlsafe(32)
    server = ThreadingHTTPServer(
        (host, port),
        create_handler(
            ui_directory=ui_directory,
            data_directory=storage,
            session_token=token,
            host=host,
            port=port,
            database_path=active_database,
            public_host=display_host,
            secure_transport=secure_transport,
        ),
    )
    if tls_context is not None:
        server.socket = tls_context.wrap_socket(server.socket, server_side=True)
    server.daemon_threads = True
    scheme = "https" if secure_transport else "http"
    print(f"Thorio Verity browser mode: {scheme}://{display_host}:{server.server_port}/")
    print(f"Customer-local data directory: {storage}")
    print(f"Evidence workspace: {active_database}")
    if secure_transport:
        print("Customer-hosted HTTPS mode. Customer identity and workspace authorization are enabled.")
    else:
        print("Loopback-only service. Remote and LAN access are disabled.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the shared Thorio Verity application on customer-controlled infrastructure."
    )
    parser.add_argument("--host", default="127.0.0.1", help="IPv4 bind address. Remote binds require HTTPS.")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data-directory", type=Path, default=None)
    parser.add_argument("--database-path", type=Path, default=None)
    parser.add_argument("--public-host", default=None, help="Exact DNS name or IPv4 address used by browsers for HTTPS.")
    parser.add_argument("--tls-cert", type=Path, default=None, help="Customer-managed TLS certificate chain in PEM format.")
    parser.add_argument("--tls-key", type=Path, default=None, help="Customer-managed TLS private key in PEM format; protect with mode 600.")
    args = parser.parse_args()
    serve(
        host=args.host,
        port=args.port,
        data_directory=args.data_directory,
        database_path=args.database_path,
        tls_cert=args.tls_cert,
        tls_key=args.tls_key,
        public_host=args.public_host,
    )


if __name__ == "__main__":
    main()
