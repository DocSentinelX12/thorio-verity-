"""Customer-local, immutable version history for assurance policy documents."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .assurance_policy import validate_policy_document


class PolicyStore:
    """Persist policy versions in the customer's existing local evidence database."""

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path)
        if str(database_path) == ":memory:":
            raise ValueError("policy storage requires a durable customer-local database path")
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS assurance_policy_versions (
                    policy_id TEXT NOT NULL,
                    version INTEGER NOT NULL CHECK (version >= 1),
                    document_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (policy_id, version)
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_assurance_policy_versions_created "
                "ON assurance_policy_versions(created_at, policy_id, version)"
            )

    def save_policy(self, document: Any) -> dict[str, Any]:
        """Append a new immutable version, leaving prior versions untouched."""
        if not isinstance(document, dict) or not isinstance(document.get("policy_id"), str):
            raise ValueError("policy document must contain a policy_id")
        policy_id = document["policy_id"]
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT MAX(version) AS latest FROM assurance_policy_versions WHERE policy_id = ?",
                (policy_id,),
            ).fetchone()
            if row["latest"] is None:
                count = connection.execute(
                    "SELECT COUNT(DISTINCT policy_id) AS total FROM assurance_policy_versions"
                ).fetchone()["total"]
                if count >= 100:
                    raise ValueError("customer installation supports at most 100 assurance policies")
            next_version = (row["latest"] or 0) + 1
            normalized = validate_policy_document(
                document, assigned_version=next_version
            )
            encoded = json.dumps(
                normalized, ensure_ascii=False, sort_keys=True,
                separators=(",", ":"), allow_nan=False,
            )
            if len(encoded.encode("utf-8")) > 256 * 1024:
                raise ValueError("policy document exceeds the 256 KiB size limit")
            created_at = datetime.now(timezone.utc).isoformat()
            connection.execute(
                """
                INSERT INTO assurance_policy_versions
                    (policy_id, version, document_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (policy_id, next_version, encoded, created_at),
            )
            return normalized

    def get_policy(
        self, policy_id: str, *, version: int | None = None
    ) -> dict[str, Any] | None:
        if not isinstance(policy_id, str) or not policy_id:
            raise ValueError("policy_id must be non-empty text")
        if version is not None and (type(version) is not int or version < 1):
            raise ValueError("policy version must be a positive integer")
        with self._connect() as connection:
            if version is None:
                row = connection.execute(
                    """
                    SELECT document_json FROM assurance_policy_versions
                    WHERE policy_id = ? ORDER BY version DESC LIMIT 1
                    """,
                    (policy_id,),
                ).fetchone()
            else:
                row = connection.execute(
                    """
                    SELECT document_json FROM assurance_policy_versions
                    WHERE policy_id = ? AND version = ?
                    """,
                    (policy_id, version),
                ).fetchone()
        return json.loads(row["document_json"]) if row is not None else None

    def list_policies(
        self, scope: dict[str, str] | None = None
    ) -> list[dict[str, Any]]:
        if scope is not None and not isinstance(scope, dict):
            raise ValueError("policy scope filter must be an object")
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT p.document_json
                FROM assurance_policy_versions AS p
                JOIN (
                    SELECT policy_id, MAX(version) AS latest_version
                    FROM assurance_policy_versions GROUP BY policy_id
                ) AS latest
                ON p.policy_id = latest.policy_id AND p.version = latest.latest_version
                ORDER BY p.policy_id
                """
            ).fetchall()
        policies = [json.loads(row["document_json"]) for row in rows]
        if scope is None:
            return policies
        return [
            policy for policy in policies
            if all(policy["scope"].get(key) == value for key, value in scope.items())
        ]
