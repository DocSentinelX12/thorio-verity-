"""Customer-local registry for isolated agency/client evidence workspaces."""

from __future__ import annotations

import os
import re
import sqlite3
import sys
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .evidence_store import EvidenceStore

_WORKSPACE_ID = re.compile(r"^[0-9a-f]{32}$")


def default_data_directory() -> Path:
    """Match the desktop and local browser application's durable data location."""
    if os.name == "nt":
        root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return root / "Thorio Verity"


class WorkspaceStore:
    """Maintain named client workspaces with physically separate evidence files.

    This is a local single-operator workspace boundary. It is not user
    authentication, team authorization, or remote tenant isolation.
    """

    def __init__(self, data_directory: str | Path | None = None) -> None:
        self.root = (Path(data_directory) if data_directory is not None else default_data_directory()).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.workspace_root = self.root / "workspaces"
        self.workspace_root.mkdir(mode=0o700, exist_ok=True)
        if self.workspace_root.resolve().parent != self.root:
            raise ValueError("workspace directory must remain inside the customer data directory")
        self.registry_path = self.root / "workspaces.sqlite3"
        try:
            os.chmod(self.root, 0o700)
            os.chmod(self.workspace_root, 0o700)
        except OSError:
            pass
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS workspaces (
                    workspace_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1))
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_workspaces_created "
                "ON workspaces(created_at, workspace_id)"
            )

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.registry_path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _validate_name(name: Any) -> str:
        if not isinstance(name, str):
            raise ValueError("workspace name must be text")
        normalized = name.strip()
        if not normalized or len(normalized) > 80:
            raise ValueError("workspace name must contain between 1 and 80 characters")
        if any(ord(char) < 32 or ord(char) == 127 for char in normalized):
            raise ValueError("workspace name must not contain control characters")
        return normalized

    def _database_path(self, workspace_id: str) -> Path:
        if not isinstance(workspace_id, str) or not _WORKSPACE_ID.fullmatch(workspace_id):
            raise ValueError("workspace_id is invalid")
        directory = (self.workspace_root / workspace_id).resolve()
        if directory.parent != self.workspace_root.resolve():
            raise ValueError("workspace path is outside the customer data directory")
        return directory / "evidence.sqlite3"

    def list_workspaces(self) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT workspace_id, name, created_at, archived "
                "FROM workspaces ORDER BY created_at, workspace_id"
            ).fetchall()
        return [
            {
                "workspace_id": row["workspace_id"],
                "name": row["name"],
                "created_at": row["created_at"],
                "archived": bool(row["archived"]),
                "database_path": str(self._database_path(row["workspace_id"])),
            }
            for row in rows
        ]

    def create_workspace(self, name: Any) -> dict[str, Any]:
        normalized = self._validate_name(name)
        workspace_id = uuid.uuid4().hex
        directory = self.workspace_root / workspace_id
        database_path = self._database_path(workspace_id)
        directory.mkdir(mode=0o700)
        try:
            EvidenceStore(database_path)
            try:
                os.chmod(database_path, 0o600)
            except OSError:
                pass
            created_at = datetime.now(timezone.utc).isoformat()
            with self._connect() as connection:
                connection.execute(
                    "INSERT INTO workspaces(workspace_id, name, created_at) VALUES (?, ?, ?)",
                    (workspace_id, normalized, created_at),
                )
            return {
                "workspace_id": workspace_id,
                "name": normalized,
                "created_at": created_at,
                "archived": False,
                "database_path": str(database_path),
            }
        except BaseException:
            import shutil
            shutil.rmtree(directory, ignore_errors=True)
            raise

    def open_workspace(self, workspace_id: Any) -> dict[str, Any]:
        database_path = self._database_path(workspace_id)
        with self._connect() as connection:
            row = connection.execute(
                "SELECT workspace_id, name, created_at, archived "
                "FROM workspaces WHERE workspace_id = ?",
                (workspace_id,),
            ).fetchone()
        if row is None:
            raise FileNotFoundError("the selected client workspace was not found")
        if row["archived"]:
            raise PermissionError("the selected client workspace is archived")
        if not database_path.is_file():
            raise FileNotFoundError("the selected client workspace evidence database is missing")
        try:
            with sqlite3.connect(database_path.as_uri() + "?mode=ro", uri=True) as database:
                check = database.execute("PRAGMA quick_check").fetchone()
                if not check or check[0] != "ok":
                    raise ValueError("the selected client workspace evidence database failed its integrity check")
        except sqlite3.Error as exc:
            raise ValueError("the selected client workspace evidence database is unreadable") from exc
        return {
            "workspace_id": row["workspace_id"],
            "name": row["name"],
            "created_at": row["created_at"],
            "archived": bool(row["archived"]),
            "database_path": str(database_path),
        }
