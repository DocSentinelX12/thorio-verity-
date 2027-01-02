"""Portable JSON Evidence Passport export and offline integrity verification."""

import hashlib
import json
import os
from pathlib import Path
from typing import Any

_FORMAT = "thorio-verity-evidence-passport"
_FORMAT_VERSION = 1


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def _validate_workflow_steps(value: Any) -> None:
    if not isinstance(value, list) or len(value) > 50:
        raise ValueError("evidence workflow steps are invalid")
    for step in value:
        if not isinstance(step, dict):
            raise ValueError("evidence workflow step must be an object")
        if set(step) - {"step_id", "type", "status", "attempts", "selected_path", "condition_passed", "tool_calls"}:
            raise ValueError("evidence workflow step contains unsupported fields")
        if (
            not isinstance(step.get("step_id"), str)
            or not 1 <= len(step["step_id"]) <= 80
            or not isinstance(step.get("type"), str)
            or step["type"] not in {"agent", "mcp_tool", "branch", "end"}
            or not isinstance(step.get("status"), str)
            or step["status"] not in {"passed", "failed"}
        ):
            raise ValueError("evidence workflow step identity or status is invalid")
        if "attempts" in step and (
            type(step["attempts"]) is not int or not 1 <= step["attempts"] <= 3
        ):
            raise ValueError("evidence workflow step attempts are invalid")
        if "selected_path" in step and (
            not isinstance(step["selected_path"], str) or len(step["selected_path"]) > 80
        ):
            raise ValueError("evidence workflow selected path is invalid")
        if "condition_passed" in step and type(step["condition_passed"]) is not bool:
            raise ValueError("evidence workflow branch outcome is invalid")
        if "tool_calls" in step:
            calls = step["tool_calls"]
            if not isinstance(calls, list) or len(calls) > 10:
                raise ValueError("evidence workflow tool calls are invalid")
            for call in calls:
                if (
                    not isinstance(call, dict)
                    or set(call) != {"name", "status"}
                    or not isinstance(call["name"], str)
                    or not 1 <= len(call["name"]) <= 128
                    or not isinstance(call["status"], str)
                    or call["status"] not in {"completed", "failed", "unknown"}
                ):
                    raise ValueError("evidence workflow tool audit is invalid")


def _validate_policy_decisions(value: Any) -> None:
    """Reuse the evidence store's strict sanitizer for portable policy evidence."""
    from .evidence_store import EvidenceStore

    EvidenceStore._sanitize_result({
        "scenario_id": "passport-policy-validation",
        "passed": True,
        "checks": [{"index": 0, "type": "validation", "expected": "valid", "passed": True}],
        "policy_decisions": value,
    })


def build_passport(record: dict[str, Any]) -> dict[str, Any]:
    """Create a portable passport from a record returned by EvidenceStore."""
    if not isinstance(record, dict):
        raise ValueError("evidence record must be an object")
    result = record.get("result")
    required = ("run_id", "created_at", "scenario_id", "passed", "previous_hash", "result", "record_hash")
    if any(key not in record for key in required):
        raise ValueError("evidence record is missing required fields")
    if not isinstance(result, dict):
        raise ValueError("evidence result must be an object")
    base_fields = {"evidence_version", "scenario_id", "passed", "checks"}
    version = result.get("evidence_version")
    optional_fields = set()
    if version == 2:
        optional_fields.update(field for field in ("agent", "workflow_steps", "policy_decisions") if field in result)
    expected_fields = base_fields | optional_fields
    if set(result) != expected_fields:
        raise ValueError("evidence result contains unsupported or potentially sensitive fields")
    if type(version) is not int or version not in {1, 2}:
        raise ValueError("unsupported evidence result version")
    if "workflow_steps" in result:
        if version != 2:
            raise ValueError("workflow evidence requires evidence version 2")
        _validate_workflow_steps(result["workflow_steps"])
    if "policy_decisions" in result:
        if version != 2:
            raise ValueError("policy evidence requires evidence version 2")
        _validate_policy_decisions(result["policy_decisions"])
    if "agent" in result:
        agent = result["agent"]
        allowed_agent_fields = {"agent_id", "name", "version", "adapter_type", "model"}
        if (
            version != 2
            or not isinstance(agent, dict)
            or set(agent) - allowed_agent_fields
            or "adapter_type" not in agent
            or any(
                not isinstance(value, str)
                or not 1 <= len(value) <= 256
                or any(ord(char) < 32 or ord(char) == 127 for char in value)
                for value in agent.values()
            )
        ):
            raise ValueError("evidence agent metadata is invalid")
    if not isinstance(result.get("checks"), list) or not result["checks"]:
        raise ValueError("evidence result checks must be a non-empty list")
    result_json = _canonical_json(result)
    payload = {
        "run_id": record["run_id"],
        "created_at": record["created_at"],
        "scenario_id": record["scenario_id"],
        "passed": record["passed"],
        "result_json": result_json,
        "previous_hash": record["previous_hash"],
    }
    if not isinstance(record["run_id"], str) or not isinstance(record["created_at"], str):
        raise ValueError("evidence run ID and timestamp must be strings")
    if not isinstance(record["scenario_id"], str) or type(record["passed"]) is not bool:
        raise ValueError("evidence scenario ID or outcome has an invalid type")
    if result.get("scenario_id") != record["scenario_id"] or result.get("passed") is not record["passed"]:
        raise ValueError("evidence metadata does not match its result")
    calculated = _hash(payload)
    if calculated != record["record_hash"]:
        raise ValueError("evidence record hash is invalid")
    return {
        "format": _FORMAT,
        "format_version": _FORMAT_VERSION,
        "record": {
            "run_id": record["run_id"],
            "created_at": record["created_at"],
            "scenario_id": record["scenario_id"],
            "passed": record["passed"],
            "result": result,
            "previous_hash": record["previous_hash"],
        },
        "integrity": {
            "algorithm": "SHA-256",
            "record_hash": calculated,
            "scope": "The canonical record fields and sanitized result included in this passport.",
        },
        "limitations": [
            "This hash detects changes to the exported record; it is not a digital signature.",
            "It does not independently prove who created the record or when it was created.",
            "A passing result is evidence only for the listed checks and conditions, not a guarantee of agent safety.",
        ],
    }


def verify_passport(passport: dict[str, Any]) -> dict[str, Any]:
    """Verify the internal SHA-256 integrity of an exported passport."""
    if not isinstance(passport, dict) or passport.get("format") != _FORMAT:
        return {"valid": False, "reason": "unsupported_format"}
    if type(passport.get("format_version")) is not int or passport.get("format_version") != _FORMAT_VERSION:
        return {"valid": False, "reason": "unsupported_version"}
    record = passport.get("record")
    integrity = passport.get("integrity")
    if not isinstance(record, dict) or not isinstance(integrity, dict):
        return {"valid": False, "reason": "malformed_passport"}
    result = record.get("result")
    if not isinstance(result, dict):
        return {"valid": False, "reason": "malformed_result"}
    base_fields = {"evidence_version", "scenario_id", "passed", "checks"}
    version = result.get("evidence_version")
    optional_fields = set()
    if version == 2:
        optional_fields.update(field for field in ("agent", "workflow_steps", "policy_decisions") if field in result)
    expected_fields = base_fields | optional_fields
    if set(result) != expected_fields:
        return {"valid": False, "reason": "malformed_result"}
    if type(version) is not int or version not in {1, 2}:
        return {"valid": False, "reason": "unsupported_result_version"}
    if "workflow_steps" in result:
        if version != 2:
            return {"valid": False, "reason": "unsupported_workflow_evidence_version"}
        try:
            _validate_workflow_steps(result["workflow_steps"])
        except ValueError:
            return {"valid": False, "reason": "malformed_workflow_steps"}
    if "policy_decisions" in result:
        if version != 2:
            return {"valid": False, "reason": "unsupported_policy_evidence_version"}
        try:
            _validate_policy_decisions(result["policy_decisions"])
        except ValueError:
            return {"valid": False, "reason": "malformed_policy_decisions"}
    if "agent" in result:
        agent = result["agent"]
        allowed_agent_fields = {"agent_id", "name", "version", "adapter_type", "model"}
        if (
            version != 2
            or not isinstance(agent, dict)
            or set(agent) - allowed_agent_fields
            or "adapter_type" not in agent
            or any(
                not isinstance(value, str)
                or not 1 <= len(value) <= 256
                or any(ord(char) < 32 or ord(char) == 127 for char in value)
                for value in agent.values()
            )
        ):
            return {"valid": False, "reason": "malformed_agent_metadata"}
    if not isinstance(result.get("checks"), list) or not result["checks"]:
        return {"valid": False, "reason": "malformed_result"}
    if (
        result.get("scenario_id") != record.get("scenario_id")
        or result.get("passed") is not record.get("passed")
    ):
        return {"valid": False, "reason": "record_metadata_mismatch"}
    try:
        payload = {
            "run_id": record["run_id"],
            "created_at": record["created_at"],
            "scenario_id": record["scenario_id"],
            "passed": record["passed"],
            "result_json": _canonical_json(result),
            "previous_hash": record["previous_hash"],
        }
        calculated = _hash(payload)
    except (KeyError, TypeError, ValueError):
        return {"valid": False, "reason": "malformed_record"}
    if integrity.get("algorithm") != "SHA-256" or integrity.get("record_hash") != calculated:
        return {"valid": False, "reason": "hash_mismatch"}
    return {"valid": True, "record_hash": calculated}


def write_passport(path: str | Path, record: dict[str, Any]) -> dict[str, Any]:
    """Write a verified passport to a new file without overwriting an existing file."""
    passport = build_passport(record)
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    descriptor = os.open(destination, flags, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as output:
            json.dump(passport, output, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
            output.write("\n")
    except Exception:
        try:
            destination.unlink()
        except OSError:
            pass
        raise
    return {"path": str(destination), "verification": verify_passport(passport)}
