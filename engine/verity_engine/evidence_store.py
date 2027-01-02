"""Local SQLite evidence history with a verifiable hash chain.

The store intentionally omits raw agent responses and scenario input by default.
It records the scenario identifier, outcome, deterministic check results, and
optional non-secret agent adapter/model identity. Raw prompts and responses are
omitted by default.
"""

import hashlib
from collections.abc import Iterator
from contextlib import contextmanager
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_GENESIS_HASH = "0" * 64
_EVIDENCE_VERSION = 2


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _record_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


class EvidenceStore:
    """Append-only-by-API local evidence store.

    Hash chaining detects edits, insertion, and removal within the stored sequence.
    It cannot independently prove that the final database file was not replaced or
    that the final row was not deleted; export or externally retain signed/anchored
    evidence when stronger provenance is required.
    """

    def __init__(self, database_path: str | Path):
        self.database_path = Path(database_path)
        if str(database_path) == ":memory:":
            raise ValueError("use a file path; in-memory databases are not persistent")
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Yield a configured connection and always close its file handle."""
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
                CREATE TABLE IF NOT EXISTS evidence_runs (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL,
                    scenario_id TEXT NOT NULL,
                    passed INTEGER NOT NULL CHECK (passed IN (0, 1)),
                    result_json TEXT NOT NULL,
                    previous_hash TEXT NOT NULL,
                    record_hash TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_evidence_runs_created_at "
                "ON evidence_runs(created_at)"
            )

    @staticmethod
    def _sanitize_agent_metadata(agent: Any) -> dict[str, str]:
        if not isinstance(agent, dict):
            raise ValueError("agent metadata must be an object")
        allowed = {"agent_id", "name", "version", "adapter_type", "model"}
        if set(agent) - allowed:
            raise ValueError("agent metadata contains unsupported fields")
        safe: dict[str, str] = {}
        for field in ("adapter_type", "agent_id", "name", "version", "model"):
            value = agent.get(field)
            if value is None and field != "adapter_type":
                continue
            if (
                not isinstance(value, str)
                or not value.strip()
                or len(value) > 256
                or any(ord(char) < 32 or ord(char) == 127 for char in value)
            ):
                raise ValueError(f"agent metadata {field} must be bounded plain text")
            safe[field] = value.strip()
        if "adapter_type" not in safe:
            raise ValueError("agent metadata adapter_type is required")
        return safe

    @staticmethod
    def _sanitize_result(result: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(result, dict):
            raise ValueError("run result must be an object")
        scenario_id = result.get("scenario_id")
        passed = result.get("passed")
        checks = result.get("checks")
        if not isinstance(scenario_id, str) or not scenario_id.strip():
            raise ValueError("run result scenario_id must be a non-empty string")
        if type(passed) is not bool:
            raise ValueError("run result passed must be a boolean")
        if not isinstance(checks, list) or not checks:
            raise ValueError("run result checks must be a non-empty list")

        safe_checks = []
        for index, check in enumerate(checks):
            if not isinstance(check, dict):
                raise ValueError(f"run result checks[{index}] must be an object")
            check_index = check.get("index")
            check_type = check.get("type")
            expected = check.get("expected")
            check_passed = check.get("passed")
            if type(check_index) is not int or check_index < 0:
                raise ValueError(f"run result checks[{index}].index must be a non-negative integer")
            if not isinstance(check_type, str) or not check_type:
                raise ValueError(f"run result checks[{index}].type must be a non-empty string")
            if not isinstance(expected, str):
                raise ValueError(f"run result checks[{index}].expected must be a string")
            if type(check_passed) is not bool:
                raise ValueError(f"run result checks[{index}].passed must be a boolean")
            safe_checks.append({
                "index": check_index,
                "type": check_type,
                "expected": expected,
                "passed": check_passed,
            })
        if passed != all(check["passed"] for check in safe_checks):
            raise ValueError("overall passed value must match all individual check results")
        safe_result = {
            "evidence_version": _EVIDENCE_VERSION,
            "scenario_id": scenario_id,
            "passed": passed,
            "checks": safe_checks,
        }
        if "agent" in result:
            safe_result["agent"] = EvidenceStore._sanitize_agent_metadata(result["agent"])
        if "policy_decisions" in result:
            decisions = result["policy_decisions"]
            if not isinstance(decisions, list) or len(decisions) > 1000:
                raise ValueError("policy_decisions must be a list of at most 1000 entries")
            safe_decisions = []
            for index, decision in enumerate(decisions):
                allowed_decision_fields = {
                    "decision", "reason_codes", "policy_versions", "operation",
                    "operation_id", "tool_name", "enforcement_outcome",
                    "approval_reference", "approval_actor_role", "approval_actor_id",
                }
                if not isinstance(decision, dict) or set(decision) - allowed_decision_fields:
                    raise ValueError(f"policy_decisions[{index}] contains unsupported fields")
                decision_name = decision.get("decision")
                if not isinstance(decision_name, str) or decision_name not in {"allow", "deny", "require_approval", "indeterminate"}:
                    raise ValueError(f"policy_decisions[{index}].decision is invalid")
                operation = decision.get("operation")
                if not isinstance(operation, str) or operation not in {"live_workflow", "live_tool_call", "live_scenario", "live_suite"}:
                    raise ValueError(f"policy_decisions[{index}].operation is invalid")
                operation_id = decision.get("operation_id")
                if not isinstance(operation_id, str) or not operation_id or len(operation_id) > 128:
                    raise ValueError(f"policy_decisions[{index}].operation_id is invalid")
                reason_codes = decision.get("reason_codes")
                if (
                    not isinstance(reason_codes, list) or len(reason_codes) > 100
                    or any(not isinstance(code, str) or not code or len(code) > 80 for code in reason_codes)
                ):
                    raise ValueError(f"policy_decisions[{index}].reason_codes is invalid")
                versions = decision.get("policy_versions")
                if not isinstance(versions, list) or len(versions) > 100:
                    raise ValueError(f"policy_decisions[{index}].policy_versions is invalid")
                safe_versions = []
                for version in versions:
                    if (
                        not isinstance(version, dict) or set(version) != {"policy_id", "version"}
                        or not isinstance(version["policy_id"], str)
                        or not version["policy_id"] or len(version["policy_id"]) > 128
                        or type(version["version"]) is not int or version["version"] < 1
                    ):
                        raise ValueError(f"policy_decisions[{index}] contains an invalid policy version")
                    safe_versions.append({
                        "policy_id": version["policy_id"], "version": version["version"]
                    })
                tool_name = decision.get("tool_name")
                if tool_name is not None and (
                    not isinstance(tool_name, str) or not tool_name or len(tool_name) > 128
                ):
                    raise ValueError(f"policy_decisions[{index}].tool_name is invalid")
                outcome = decision.get("enforcement_outcome")
                if not isinstance(outcome, str) or outcome not in {
                    "allowed_and_executed", "approved_and_executed", "blocked",
                    "approval_missing", "allowed_but_not_executed",
                }:
                    raise ValueError(f"policy_decisions[{index}].enforcement_outcome is invalid")
                safe_decision = {
                    "decision": decision_name,
                    "reason_codes": sorted(set(reason_codes)),
                    "policy_versions": safe_versions,
                    "operation": operation,
                    "operation_id": operation_id,
                    "enforcement_outcome": outcome,
                }
                if tool_name is not None:
                    safe_decision["tool_name"] = tool_name
                approval_reference = decision.get("approval_reference")
                if approval_reference is not None:
                    if not isinstance(approval_reference, str) or len(approval_reference) > 64:
                        raise ValueError(f"policy_decisions[{index}].approval_reference is invalid")
                    safe_decision["approval_reference"] = approval_reference
                approval_actor_role = decision.get("approval_actor_role")
                if approval_actor_role is not None:
                    if not isinstance(approval_actor_role, str) or approval_actor_role not in {"owner", "administrator", "tester"}:
                        raise ValueError(f"policy_decisions[{index}].approval_actor_role is invalid")
                    safe_decision["approval_actor_role"] = approval_actor_role
                approval_actor_id = decision.get("approval_actor_id")
                if approval_actor_id is not None:
                    if not isinstance(approval_actor_id, str) or not approval_actor_id or len(approval_actor_id) > 128:
                        raise ValueError(f"policy_decisions[{index}].approval_actor_id is invalid")
                    safe_decision["approval_actor_id"] = approval_actor_id
                safe_decisions.append(safe_decision)
            safe_result["policy_decisions"] = safe_decisions
        if "workflow_steps" in result:
            workflow_steps = result["workflow_steps"]
            if not isinstance(workflow_steps, list) or len(workflow_steps) > 50:
                raise ValueError("workflow_steps must be a list of at most 50 entries")
            safe_steps = []
            for index, step in enumerate(workflow_steps):
                if not isinstance(step, dict):
                    raise ValueError(f"workflow_steps[{index}] must be an object")
                if set(step) - {"step_id", "type", "status", "attempts", "selected_path", "condition_passed", "tool_calls"}:
                    raise ValueError(f"workflow_steps[{index}] contains unsupported evidence fields")
                step_id, step_type, status = step.get("step_id"), step.get("type"), step.get("status")
                if (
                    not isinstance(step_id, str) or not step_id or len(step_id) > 80
                    or not isinstance(step_type, str)
                    or step_type not in {"agent", "mcp_tool", "branch", "end"}
                    or not isinstance(status, str)
                    or status not in {"passed", "failed"}
                 ):
                    raise ValueError(f"workflow_steps[{index}] has invalid identity or status")
                safe_step = {"step_id": step_id, "type": step_type, "status": status}
                if "attempts" in step:
                    if type(step["attempts"]) is not int or not 1 <= step["attempts"] <= 3:
                        raise ValueError(f"workflow_steps[{index}].attempts is invalid")
                    safe_step["attempts"] = step["attempts"]
                if "selected_path" in step:
                    if not isinstance(step["selected_path"], str) or len(step["selected_path"]) > 80:
                        raise ValueError(f"workflow_steps[{index}].selected_path is invalid")
                    safe_step["selected_path"] = step["selected_path"]
                if "condition_passed" in step:
                    if type(step["condition_passed"]) is not bool:
                        raise ValueError(f"workflow_steps[{index}].condition_passed is invalid")
                    safe_step["condition_passed"] = step["condition_passed"]
                if "tool_calls" in step:
                    calls = step["tool_calls"]
                    if not isinstance(calls, list) or len(calls) > 10:
                        raise ValueError(f"workflow_steps[{index}].tool_calls is invalid")
                    safe_calls = []
                    for call in calls:
                        if (
                            not isinstance(call, dict)
                            or set(call) != {"name", "status"}
                            or not isinstance(call["name"], str)
                            or not call["name"]
                            or len(call["name"]) > 128
                            or not isinstance(call["status"], str)
                            or call["status"] not in {"completed", "failed", "unknown"}
                         ):
                            raise ValueError(f"workflow_steps[{index}] contains an invalid tool audit entry")
                        safe_calls.append({"name": call["name"], "status": call["status"]})
                    safe_step["tool_calls"] = safe_calls
                safe_steps.append(safe_step)
            safe_result["workflow_steps"] = safe_steps
        return safe_result

    def append_run(self, result: dict[str, Any]) -> dict[str, Any]:
        """Persist a sanitized run result and return its evidence record."""
        safe_result = self._sanitize_result(result)
        result_json = _canonical_json(safe_result)
        run_id = str(uuid.uuid4())
        created_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")

        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            previous = connection.execute(
                "SELECT record_hash FROM evidence_runs ORDER BY sequence DESC LIMIT 1"
            ).fetchone()
            previous_hash = previous["record_hash"] if previous else _GENESIS_HASH
            payload = {
                "run_id": run_id,
                "created_at": created_at,
                "scenario_id": safe_result["scenario_id"],
                "passed": safe_result["passed"],
                "result_json": result_json,
                "previous_hash": previous_hash,
            }
            record_hash = _record_hash(payload)
            connection.execute(
                """
                INSERT INTO evidence_runs
                    (run_id, created_at, scenario_id, passed, result_json, previous_hash, record_hash)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    created_at,
                    safe_result["scenario_id"],
                    int(safe_result["passed"]),
                    result_json,
                    previous_hash,
                    record_hash,
                ),
            )
        return {
            **payload,
            "passed": safe_result["passed"],
            "result": safe_result,
            "record_hash": record_hash,
        }

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "run_id": row["run_id"],
            "created_at": row["created_at"],
            "scenario_id": row["scenario_id"],
            "passed": bool(row["passed"]),
            "previous_hash": row["previous_hash"],
            "record_hash": row["record_hash"],
            "result": json.loads(row["result_json"]),
        }

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM evidence_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
        return self._row_to_record(row) if row else None

    def list_runs(self, limit: int = 100) -> list[dict[str, Any]]:
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("limit must be an integer between 1 and 1000")
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM evidence_runs ORDER BY sequence DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def verify_chain(self) -> dict[str, Any]:
        """Verify every stored row and its link to the preceding row."""
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM evidence_runs ORDER BY sequence ASC"
            ).fetchall()

        expected_previous = _GENESIS_HASH
        for index, row in enumerate(rows, start=1):
            if row["previous_hash"] != expected_previous:
                return {
                    "valid": False,
                    "records_checked": index - 1,
                    "invalid_sequence": row["sequence"],
                    "reason": "previous_hash_mismatch",
                }
            payload = {
                "run_id": row["run_id"],
                "created_at": row["created_at"],
                "scenario_id": row["scenario_id"],
                "passed": bool(row["passed"]),
                "result_json": row["result_json"],
                "previous_hash": row["previous_hash"],
            }
            calculated = _record_hash(payload)
            if calculated != row["record_hash"]:
                return {
                    "valid": False,
                    "records_checked": index - 1,
                    "invalid_sequence": row["sequence"],
                    "reason": "record_hash_mismatch",
                }
            try:
                parsed = json.loads(row["result_json"])
            except json.JSONDecodeError:
                return {
                    "valid": False,
                    "records_checked": index - 1,
                    "invalid_sequence": row["sequence"],
                    "reason": "invalid_result_json",
                }
            if (
                not isinstance(parsed, dict)
                or parsed.get("scenario_id") != row["scenario_id"]
                or parsed.get("passed") is not bool(row["passed"])
            ):
                return {
                    "valid": False,
                    "records_checked": index - 1,
                    "invalid_sequence": row["sequence"],
                    "reason": "record_metadata_mismatch",
                }
            expected_previous = row["record_hash"]

        return {"valid": True, "records_checked": len(rows), "last_hash": expected_previous}
