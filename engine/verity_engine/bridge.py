"""Local JSON-lines bridge for the Thorio Verity desktop application.

The bridge uses stdin/stdout only. It does not open a network listener or
contact Thorio-hosted services. Every operation is an explicit request.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import uuid
from pathlib import Path
from typing import Any, BinaryIO

from . import __version__
from .evidence_store import EvidenceStore
from .workspace_store import WorkspaceStore
from .access_control import AccessControlStore
from .installation_backup import (
    create_installation_backup,
    restore_installation_backup,
    verify_installation_backup,
)
from .agent_profiles import AgentProfile, compare_agent_versions
from .agent_store import AgentProfileStore
from .suite import run_agent_suite
from .execution import execute_and_record
from .openai_compatible import OpenAICompatibleAdapter
from .mcp_stdio import StdioMCPClient
from .reports import write_store_html_report
from .runner import validate_scenario
from .scenario_io import load_scenario
from .tool_audit import evaluate_tool_usage_policy
from .trace_io import load_otlp_json
from .passport import verify_passport, write_passport
from .workflow import run_workflow, validate_workflow
from .policy_store import PolicyStore
from .assurance_policy import evaluate_assurance_policies

_MAX_REQUEST_BYTES = 1024 * 1024
_MAX_RESPONSE_BYTES = 5 * 1024 * 1024
_ENGINE_VERSION = __version__

_ACTION_FIELDS = {
    "health": {"id", "action"},
    "identity_status": {"id", "action"},
    "list_security_audit": {"id", "action", "limit"},
    "list_assurance_policies": {"id", "action", "database_path"},
    "get_assurance_policy": {"id", "action", "database_path", "policy_id", "version"},
    "save_assurance_policy": {"id", "action", "database_path", "policy"},
    "list_agent_profiles": {"id", "action", "database_path"},
    "get_agent_profile": {"id", "action", "database_path", "agent_id", "version"},
    "list_agent_profile_versions": {"id", "action", "database_path", "agent_id"},
    "save_agent_profile": {"id", "action", "database_path", "profile"},
    "create_first_owner": {"id", "action", "username", "password"},
    "sign_in": {"id", "action", "username", "password"},
    "sign_out": {"id", "action"},
    "recover_owner": {"id", "action", "recovery_code", "new_password"},
    "rotate_owner_recovery_code": {"id", "action"},
    "change_password": {"id", "action", "current_password", "new_password"},
    "manage_credentials": {"id", "action"},
    "list_workspaces": {"id", "action"},
    "create_workspace": {"id", "action", "name"},
    "open_workspace": {"id", "action", "workspace_id"},
    "validate_scenario": {"id", "action", "scenario"},
    "import_scenario": {"id", "action", "path"},
    "import_workflow": {"id", "action", "path"},
    "export_workflow": {"id", "action", "workflow", "output_path"},
    "import_trace": {"id", "action", "path", "include_tool_metadata"},
    "audit_tool_usage": {"id", "action", "path", "allowed_tools"},
    "create_evidence_store": {"id", "action", "database_path"},
    "backup_evidence_store": {"id", "action", "database_path", "output_path"},
    "backup_installation": {"id", "action", "output_path", "passphrase"},
    "verify_installation_backup": {"id", "action", "backup_path", "passphrase"},
    "restore_installation": {"id", "action", "backup_path", "passphrase"},
    "list_evidence": {"id", "action", "database_path", "limit"},
    "verify_evidence": {"id", "action", "database_path"},
    "export_passport": {"id", "action", "database_path", "run_id", "output_path"},
    "verify_passport": {"id", "action", "path"},
    "export_report": {
        "id", "action", "database_path", "output_path", "limit",
        "brand_name", "accent_color", "thorio_attribution",
    },
    "discover_mcp": {"id", "action", "command", "env", "cwd", "timeout_seconds"},
    "export_suite_snapshot": {"id", "action", "snapshot", "output_path"},
    "load_suite_snapshot": {"id", "action", "path"},
    "compare_agent_versions": {"id", "action", "before", "after"},
    "evaluate_response": {
        "id", "action", "scenario", "response", "evidence_database_path",
        "agent_id", "agent_name", "agent_version", "model",
    },
    "run_agent_workflow": {
        "id", "action", "workflow", "agent_id", "agent_name", "agent_version",
        "base_url", "model", "api_key", "agent_timeout_seconds",
        "evidence_database_path", "user_confirmed",
    },
    "run_agent_suite": {
        "id", "action", "scenarios", "agent_id", "agent_name", "agent_version", "credential_id",
        "base_url", "model", "api_key", "timeout_seconds",
        "evidence_database_path", "user_confirmed",
    },
    "run_agent_scenario": {
        "id", "action", "scenario", "base_url", "model", "api_key",
        "timeout_seconds", "evidence_database_path", "user_confirmed",
        "agent_name", "agent_version", "agent_id",
    },
    "call_mcp_tool": {
        "id", "action", "command", "env", "cwd", "timeout_seconds",
        "tool_name", "arguments", "allowed_tools", "user_confirmed",
        "allow_incomplete_schema_validation", "evidence_database_path",
    },
}


def _error(request_id: Any, code: str, message: str) -> dict[str, Any]:
    return {
        "id": request_id,
        "ok": False,
        "error": {"code": code, "message": message},
    }


def _absolute_file(path_value: Any, field: str) -> Path:
    if not isinstance(path_value, str) or not path_value:
        raise ValueError(f"{field} must be a non-empty path string")
    path = Path(path_value)
    if not path.is_absolute():
        raise ValueError(f"{field} must be an absolute local path")
    if not path.is_file():
        raise FileNotFoundError(f"the selected local {field} does not exist")
    return path


def _existing_database(path_value: Any) -> Path:
    return _absolute_file(path_value, "evidence database")


def _persist_policy_preflight(
    database: str | Path,
    decision: dict[str, Any],
    operation: str,
    operation_id: str,
    *,
    tool_name: str | None = None,
    approval_reference: str | None = None,
    approval_actor_role: str | None = None,
    approval_actor_id: str | None = None,
) -> dict[str, Any] | None:
    """Durably record policy authorization before any protected side effect."""
    if not decision.get("policy_versions"):
        return None
    entry: dict[str, Any] = {
        "decision": decision["decision"],
        "reason_codes": decision["reason_codes"],
        "policy_versions": decision["policy_versions"],
        "operation": operation,
        "operation_id": operation_id,
        "enforcement_outcome": "allowed_but_not_executed",
    }
    if tool_name is not None:
        entry["tool_name"] = tool_name
    if approval_reference is not None:
        entry["approval_reference"] = approval_reference
    if approval_actor_role is not None:
        entry["approval_actor_role"] = approval_actor_role
    if approval_actor_id is not None:
        entry["approval_actor_id"] = approval_actor_id
    EvidenceStore(database).append_run({
        "scenario_id": "policy-preflight-" + uuid.uuid4().hex,
        "passed": True,
        "checks": [{
            "index": 0,
            "type": "policy_preflight",
            "expected": "Policy authorization durably recorded before execution",
            "passed": True,
        }],
        "policy_decisions": [entry],
    })
    return entry


def dispatch(
    request: Any, *, principal: dict[str, str] | None = None,
    access_store: AccessControlStore | None = None,
    workspace_id: str | None = None,
    data_directory: str | Path | None = None,
) -> dict[str, Any]:
    """Dispatch an engine request, enforcing trusted customer authorization when present."""
    if not isinstance(request, dict):
        return _error(None, "invalid_request", "request must be a JSON object")
    # Keep a private working copy for dispatch while immediately clearing the
    # caller-owned credential field. The engine still receives the original
    # secret from its private copy, but callers cannot accidentally retain it.
    original_request = request
    request = dict(request)
    if "api_key" in original_request:
        original_request["api_key"] = None
    desktop_session_token = request.pop("account_session", None)
    request_id = request.get("id")
    if (
        isinstance(request_id, bool)
        or not isinstance(request_id, (str, int))
        or (isinstance(request_id, str) and not 1 <= len(request_id) <= 128)
        or (isinstance(request_id, int) and abs(request_id) > 2**53 - 1)
    ):
        return _error(None, "invalid_request", "request id must be a bounded string or safe integer")
    action = request.get("action")
    if not isinstance(action, str) or action not in _ACTION_FIELDS:
        return _error(request_id, "unknown_action", "action is not supported")
    unknown_fields = set(request) - _ACTION_FIELDS[action] - {"workspace_id"}
    if unknown_fields:
        return _error(request_id, "unknown_field", "request contains unsupported fields")

    try:
        if principal is not None:
            if access_store is None:
                raise PermissionError("customer authorization context is unavailable")
            access_store.authorize(principal, action, workspace_id)
        elif action not in {
            "health", "identity_status", "create_first_owner", "sign_in",
            "sign_out", "recover_owner",
        }:
            identity = AccessControlStore(WorkspaceStore(data_directory).root)
            if not isinstance(desktop_session_token, str) or not desktop_session_token:
                raise PermissionError("customer sign-in is required")
            principal = identity.resolve_session(desktop_session_token)
            access_store = identity
            workspace_id = request.get("workspace_id")
            if workspace_id is not None and (
                not isinstance(workspace_id, str) or len(workspace_id) != 32
            ):
                raise PermissionError("access denied")
            access_store.authorize(principal, action, workspace_id)
        if principal is not None and workspace_id is not None and action in {
            "list_evidence", "verify_evidence", "backup_evidence_store",
            "export_passport", "export_report", "evaluate_response",
            "run_agent_scenario", "run_agent_suite", "run_agent_workflow",
            "list_assurance_policies", "get_assurance_policy", "save_assurance_policy",
            "list_agent_profiles", "get_agent_profile", "list_agent_profile_versions",
            "save_agent_profile", "call_mcp_tool",
        }:
            selected = WorkspaceStore(data_directory).open_workspace(workspace_id)
            for database_field in ("database_path", "evidence_database_path"):
                if database_field in request:
                    request[database_field] = selected["database_path"]
        if action == "list_assurance_policies":
            database = _existing_database(request.get("database_path"))
            result = {"policies": PolicyStore(database).list_policies()}
        elif action == "get_assurance_policy":
            database = _existing_database(request.get("database_path"))
            policy = PolicyStore(database).get_policy(
                request.get("policy_id"), version=request.get("version")
            )
            result = {"policy": policy}
        elif action == "save_assurance_policy":
            database = _existing_database(request.get("database_path"))
            result = {"policy": PolicyStore(database).save_policy(request.get("policy"))}
        elif action == "list_agent_profiles":
            database = _existing_database(request.get("database_path"))
            result = {"agents": AgentProfileStore(database).list_profiles()}
        elif action == "get_agent_profile":
            database = _existing_database(request.get("database_path"))
            result = {"profile": AgentProfileStore(database).get_profile(
                request.get("agent_id"), request.get("version")
            )}
        elif action == "list_agent_profile_versions":
            database = _existing_database(request.get("database_path"))
            result = {"versions": AgentProfileStore(database).list_versions(request.get("agent_id"))}
        elif action == "save_agent_profile":
            database = _existing_database(request.get("database_path"))
            result = {"profile": AgentProfileStore(database).save_profile(request.get("profile"))}
        elif action == "list_security_audit":
            if principal is None or access_store is None:
                raise PermissionError("customer administrator authentication is required")
            result = {"events": access_store.list_security_audit(
                principal["user_id"], request.get("limit", 200)
            )}
        elif action == "identity_status":
            identity = AccessControlStore(WorkspaceStore(data_directory).root)
            result = {"setup_required": not identity.has_owner(), "authentication": "customer-local"}
        elif action == "create_first_owner":
            identity = AccessControlStore(WorkspaceStore(data_directory).root)
            result = identity.create_first_owner(request.get("username"), request.get("password"))
        elif action == "sign_in":
            identity = AccessControlStore(WorkspaceStore(data_directory).root)
            principal = identity.authenticate(request.get("username"), request.get("password"))
            token, expires_at = identity.create_session(principal["user_id"])
            result = {"principal": principal, "session_token": token, "expires_at": expires_at}
        elif action == "sign_out":
            identity = AccessControlStore(WorkspaceStore(data_directory).root)
            if not isinstance(desktop_session_token, str) or not desktop_session_token:
                raise PermissionError("customer sign-in is required")
            identity.revoke_session(desktop_session_token)
            result = {"signed_out": True}
        elif action == "recover_owner":
            identity = AccessControlStore(WorkspaceStore(data_directory).root)
            recovered = identity.recover_owner(
                request.get("recovery_code"), request.get("new_password")
            )
            token, expires_at = identity.create_session(recovered["principal"]["user_id"])
            result = {
                "principal": recovered["principal"], "session_token": token,
                "expires_at": expires_at, "recovery_code": recovered["recovery_code"],
            }
        elif action == "rotate_owner_recovery_code":
            if principal is None or access_store is None:
                raise PermissionError("owner authentication is required")
            result = {"recovery_code": access_store.rotate_owner_recovery_code(principal["user_id"])}
        elif action == "change_password":
            if principal is None or access_store is None:
                raise PermissionError("customer sign-in is required")
            access_store.change_password(
                principal["user_id"], request.get("current_password"),
                request.get("new_password"),
            )
            token, expires_at = access_store.create_session(principal["user_id"])
            result = {"account_session": token, "expires_at": expires_at}
        elif action == "manage_credentials":
            result = {"authorized": True}
        elif action == "health":
            result = {
                "engine": "Thorio Verity",
                "version": _ENGINE_VERSION,
                "transport": "local-stdin-stdout",
                "network_listener": False,
                "actions": sorted(_ACTION_FIELDS),
            }
        elif action == "list_workspaces":
            workspaces = WorkspaceStore(data_directory).list_workspaces()
            if principal is not None and principal["role"] not in {"owner", "administrator"}:
                allowed = set(access_store.list_accessible_workspaces(principal["user_id"]))
                workspaces = [item for item in workspaces if item["workspace_id"] in allowed]
            result = {"workspaces": workspaces}
        elif action == "create_workspace":
            result = WorkspaceStore(data_directory).create_workspace(request.get("name"))
        elif action == "open_workspace":
            result = WorkspaceStore(data_directory).open_workspace(request.get("workspace_id"))
        elif action == "validate_scenario":
            scenario = request.get("scenario")
            result = validate_scenario(scenario)
        elif action == "import_scenario":
            path = _absolute_file(request.get("path"), "scenario file")
            result = load_scenario(path)
        elif action == "import_workflow":
            path = _absolute_file(request.get("path"), "workflow file")
            if path.stat().st_size > 1024 * 1024:
                raise ValueError("workflow file exceeds the 1 MiB size limit")
            try:
                workflow = json.loads(path.read_text(encoding="utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("workflow file must contain valid UTF-8 JSON") from exc
            result = validate_workflow(workflow)
        elif action == "export_workflow":
            workflow = validate_workflow(request.get("workflow"))
            output_value = request.get("output_path")
            if not isinstance(output_value, str) or not output_value or not Path(output_value).is_absolute():
                raise ValueError("output_path must be an absolute local file path")
            encoded = json.dumps(
                workflow, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
            ).encode("utf-8")
            if len(encoded) > 1024 * 1024:
                raise ValueError("workflow file exceeds the 1 MiB size limit")
            descriptor = os.open(output_value, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            try:
                with os.fdopen(descriptor, "wb") as output:
                    output.write(encoded)
            except BaseException:
                Path(output_value).unlink(missing_ok=True)
                raise
            result = {"workflow_path": output_value, "bytes": len(encoded)}
        elif action == "import_trace":
            path = _absolute_file(request.get("path"), "trace file")
            include_metadata = request.get("include_tool_metadata", False)
            if type(include_metadata) is not bool:
                raise ValueError("include_tool_metadata must be a boolean")
            result = load_otlp_json(path, include_tool_metadata=include_metadata)
        elif action == "audit_tool_usage":
            path = _absolute_file(request.get("path"), "trace file")
            trace = load_otlp_json(path, include_tool_metadata=True)
            allowed_tools = request.get("allowed_tools")
            result = evaluate_tool_usage_policy(trace, allowed_tools=allowed_tools)
        elif action == "create_evidence_store":
            path_value = request.get("database_path")
            if not isinstance(path_value, str) or not path_value:
                raise ValueError("database_path must be a non-empty path string")
            database = Path(path_value)
            if not database.is_absolute():
                raise ValueError("database_path must be an absolute local path")
            database.parent.mkdir(parents=True, exist_ok=True)
            descriptor = os.open(
                database,
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                0o600,
            )
            os.close(descriptor)
            try:
                EvidenceStore(database)
            except BaseException:
                database.unlink(missing_ok=True)
                raise
            result = {
                "database_path": str(database),
                "created": True,
                "records": 0,
            }
        elif action in {"backup_installation", "verify_installation_backup", "restore_installation"}:
            passphrase = request.get("passphrase")
            try:
                if action == "backup_installation":
                    result = create_installation_backup(
                        data_directory, request.get("output_path"), passphrase
                    )
                elif action == "verify_installation_backup":
                    result = verify_installation_backup(
                        request.get("backup_path"), passphrase
                    )
                else:
                    result = restore_installation_backup(
                        data_directory, request.get("backup_path"), passphrase
                    )
            finally:
                request["passphrase"] = None
        elif action == "backup_evidence_store":
            database = _existing_database(request.get("database_path"))
            source_integrity = EvidenceStore(database).verify_chain()
            if not source_integrity.get("valid"):
                raise ValueError("the source evidence chain is invalid; no backup was created")
            output_value = request.get("output_path")
            if not isinstance(output_value, str) or not output_value:
                raise ValueError("output_path must be a non-empty path string")
            destination = Path(output_value)
            if not destination.is_absolute():
                raise ValueError("output_path must be an absolute local path")
            if database.resolve() == destination.resolve():
                raise ValueError("backup destination must be different from the active evidence database")
            destination.parent.mkdir(parents=True, exist_ok=True)
            descriptor = os.open(
                destination,
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                0o600,
            )
            os.close(descriptor)
            try:
                with sqlite3.connect(str(database)) as source:
                    source.execute("PRAGMA query_only = ON")
                    with sqlite3.connect(str(destination)) as backup:
                        source.backup(backup)
                        integrity = backup.execute("PRAGMA integrity_check").fetchone()
                        if integrity is None or integrity[0] != "ok":
                            raise ValueError("the copied SQLite backup failed its integrity check")
                backup_integrity = EvidenceStore(destination).verify_chain()
                if not backup_integrity.get("valid"):
                    raise ValueError("the copied evidence backup failed its hash-chain verification")
                result = {
                    "backup_path": str(destination),
                    "created": True,
                    "integrity": "verified",
                    "records_checked": backup_integrity["records_checked"],
                    "last_hash": backup_integrity["last_hash"],
                }
            except BaseException:
                destination.unlink(missing_ok=True)
                raise
        elif action == "list_evidence":
            database = _existing_database(request.get("database_path"))
            limit = request.get("limit", 100)
            if type(limit) is not int or not 1 <= limit <= 1000:
                raise ValueError("limit must be an integer between 1 and 1000")
            store = EvidenceStore(database)
            result = {"records": store.list_runs(limit)}
        elif action == "verify_evidence":
            database = _existing_database(request.get("database_path"))
            store = EvidenceStore(database)
            result = store.verify_chain()
        elif action == "export_passport":
            database = _existing_database(request.get("database_path"))
            run_id = request.get("run_id")
            output_path = request.get("output_path")
            if not isinstance(run_id, str) or not 1 <= len(run_id) <= 128:
                raise ValueError("run_id must be a bounded string")
            if not isinstance(output_path, str) or not output_path or not Path(output_path).is_absolute():
                raise ValueError("output_path must be an absolute local file path")
            record = EvidenceStore(database).get_run(run_id)
            if record is None:
                raise FileNotFoundError("the selected evidence record was not found")
            result = write_passport(output_path, record)
        elif action == "verify_passport":
            path = _absolute_file(request.get("path"), "Evidence Passport file")
            if path.stat().st_size > 1024 * 1024:
                raise ValueError("Evidence Passport exceeds the 1 MiB size limit")
            try:
                passport = json.loads(path.read_text(encoding="utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("Evidence Passport must contain valid UTF-8 JSON") from exc
            result = verify_passport(passport)
        elif action == "export_report":
            database = _existing_database(request.get("database_path"))
            output_path = request.get("output_path")
            if not isinstance(output_path, str) or not output_path or not Path(output_path).is_absolute():
                raise ValueError("output_path must be an absolute local file path")
            options = {
                "limit": request.get("limit", 100),
                "brand_name": request.get("brand_name", "Thorio Verity"),
                "accent_color": request.get("accent_color", "#2457D6"),
                "thorio_attribution": request.get("thorio_attribution", True),
            }
            report_path = write_store_html_report(
                output_path, EvidenceStore(database), **options
            )
            result = {"report_path": str(report_path), "format": "html"}
        elif action == "discover_mcp":
            command = request.get("command")
            env = request.get("env", {})
            cwd = request.get("cwd")
            timeout = request.get("timeout_seconds", 10.0)
            client = StdioMCPClient(
                command=command,
                env=env,
                cwd=cwd,
                timeout_seconds=timeout,
            )
            result = client.discover()
        elif action == "evaluate_response":
            scenario = request.get("scenario")
            validate_scenario(scenario)
            response_text = request.get("response")
            if not isinstance(response_text, str):
                raise ValueError("response must be text")
            try:
                response_size = len(response_text.encode("utf-8"))
            except UnicodeEncodeError as exc:
                raise ValueError("response contains invalid Unicode") from exc
            if response_size > 512 * 1024:
                raise ValueError("captured response exceeds the 512 KiB size limit")
            database = _existing_database(request.get("evidence_database_path"))
            metadata = {"adapter_type": "captured-response"}
            for field, target in (("agent_id", "agent_id"), ("agent_name", "name"),
                                  ("agent_version", "version"), ("model", "model")):
                value = request.get(field)
                if value is not None:
                    if not isinstance(value, str) or not value.strip() or len(value) > 256:
                        raise ValueError(f"{field} must be bounded plain text")
                    metadata[target] = value
            safe_metadata = EvidenceStore._sanitize_agent_metadata(metadata)
            result = execute_and_record(
                scenario,
                lambda _prompt: response_text,
                EvidenceStore(database),
                agent_metadata=safe_metadata,
            )
        elif action == "run_agent_scenario":
            if request.get("user_confirmed") is not True:
                raise PermissionError("each agent scenario run requires explicit user confirmation")
            scenario = request.get("scenario")
            validate_scenario(scenario)
            database = _existing_database(request.get("evidence_database_path"))
            agent_metadata = {
                "adapter_type": "openai-compatible-chat",
                "model": request.get("model"),
            }
            scenario_agent_id = request.get("agent_id")
            if scenario_agent_id is not None:
                if not isinstance(scenario_agent_id, str) or not scenario_agent_id.strip() or len(scenario_agent_id) > 256:
                    raise ValueError("agent_id must be bounded plain text")
                agent_metadata["agent_id"] = scenario_agent_id
            for field in ("agent_name", "agent_version"):
                value = request.get(field)
                if value is not None:
                    if not isinstance(value, str) or not value.strip() or len(value) > 256:
                        raise ValueError(f"{field} must be plain text of at most 256 characters")
                    agent_metadata["name" if field == "agent_name" else "version"] = value
            safe_agent_metadata = EvidenceStore._sanitize_agent_metadata(agent_metadata)
            customer_policies = PolicyStore(database).list_policies()
            scenario_context = {
                "operation": "live_scenario",
                "mode": "live",
                "timeout_seconds": request.get("timeout_seconds", 45.0),
            }
            if scenario_agent_id is not None:
                scenario_context["agent_id"] = scenario_agent_id
            if workspace_id is not None:
                scenario_context["workspace_id"] = workspace_id
            scenario_decision = evaluate_assurance_policies(
                customer_policies, scenario_context
            )
            scenario_policy_decisions = []
            if scenario_decision.get("policy_versions"):
                policy_entry = {
                    "decision": scenario_decision["decision"],
                    "reason_codes": scenario_decision["reason_codes"],
                    "policy_versions": scenario_decision["policy_versions"],
                    "operation": "live_scenario",
                    "operation_id": str(request_id)[:128],
                    "enforcement_outcome": (
                        "blocked" if scenario_decision["decision"] in {"deny", "indeterminate"}
                        else "allowed_and_executed"
                    ),
                }
                if scenario_decision["decision"] == "require_approval":
                    policy_entry["enforcement_outcome"] = "approved_and_executed"
                    policy_entry["approval_reference"] = uuid.uuid4().hex
                    policy_entry["approval_actor_role"] = principal["role"]
                    policy_entry["approval_actor_id"] = str(principal["user_id"])
                if scenario_decision["decision"] not in {"deny", "indeterminate"} and scenario_decision.get("policy_versions"):
                    _persist_policy_preflight(
                        database, scenario_decision, "live_scenario", str(request_id)[:128],
                        approval_reference=policy_entry.get("approval_reference"),
                        approval_actor_role=policy_entry.get("approval_actor_role"),
                        approval_actor_id=policy_entry.get("approval_actor_id"),
                    )
                scenario_policy_decisions.append(policy_entry)
            if scenario_decision["decision"] in {"deny", "indeterminate"}:
                if "api_key" in request:
                    request["api_key"] = None
                blocked_result = {
                    "scenario_id": scenario["id"],
                    "passed": False,
                    "checks": [{
                        "index": 0, "type": "policy_decision",
                        "expected": "Scenario policy permits execution",
                        "passed": False,
                    }],
                    "agent": safe_agent_metadata,
                }
                if scenario_policy_decisions:
                    blocked_result["policy_decisions"] = scenario_policy_decisions
                blocked_evidence = EvidenceStore(database).append_run(blocked_result)
                return {
                    "id": request_id,
                    "ok": True,
                    "result": {"result": blocked_result, "evidence": blocked_evidence},
                }
            api_key = request.get("api_key")
            try:
                adapter = OpenAICompatibleAdapter(
                    base_url=request.get("base_url"),
                    model=request.get("model"),
                    api_key=api_key,
                    timeout_seconds=request.get("timeout_seconds", 45.0),
                )
            finally:
                if "api_key" in request:
                    request["api_key"] = None
                del api_key
            result = execute_and_record(
                scenario,
                adapter,
                EvidenceStore(database),
                agent_metadata=safe_agent_metadata,
                policy_decisions=scenario_policy_decisions,
            )
        elif action == "export_suite_snapshot":
            snapshot = request.get("snapshot")
            compare_agent_versions(snapshot, snapshot)
            output_value = request.get("output_path")
            if not isinstance(output_value, str) or not output_value or not Path(output_value).is_absolute():
                raise ValueError("output_path must be an absolute local file path")
            encoded = json.dumps(
                snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
            ).encode("utf-8")
            if len(encoded) > 1024 * 1024:
                raise ValueError("suite snapshot exceeds the 1 MiB size limit")
            descriptor = os.open(
                output_value, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600
            )
            try:
                with os.fdopen(descriptor, "wb") as output:
                    output.write(encoded)
            except BaseException:
                Path(output_value).unlink(missing_ok=True)
                raise
            result = {"snapshot_path": output_value, "bytes": len(encoded)}
        elif action == "load_suite_snapshot":
            path = _absolute_file(request.get("path"), "suite snapshot")
            if path.stat().st_size > 1024 * 1024:
                raise ValueError("suite snapshot exceeds the 1 MiB size limit")
            snapshot = json.loads(path.read_text(encoding="utf-8"))
            compare_agent_versions(snapshot, snapshot)
            result = {"snapshot": snapshot}
        elif action == "compare_agent_versions":
            result = compare_agent_versions(
                request.get("before"), request.get("after")
            )
        elif action == "run_agent_suite":
            if request.get("user_confirmed") is not True:
                raise PermissionError("each agent suite requires explicit user confirmation")
            scenarios = request.get("scenarios")
            database = _existing_database(request.get("evidence_database_path"))
            agent_id = request.get("agent_id")
            agent_name = request.get("agent_name")
            agent_version = request.get("agent_version")
            model = request.get("model")
            for field, value in (("agent_id", agent_id), ("agent_name", agent_name),
                                 ("agent_version", agent_version), ("model", model)):
                if not isinstance(value, str) or not value.strip() or len(value) > 256:
                    raise ValueError(f"{field} must be non-empty plain text of at most 256 characters")
            profile = AgentProfile(
                agent_id=agent_id,
                display_name=agent_name,
                version=agent_version,
                adapter_type="openai-compatible-chat",
            )
            agent_timeout = request.get("timeout_seconds", 45.0)
            if not isinstance(scenarios, list) or not 1 <= len(scenarios) <= 10:
                raise ValueError("scenarios must contain between 1 and 10 entries")
            validated_scenarios = [validate_scenario(item) for item in scenarios]
            if len({item["id"] for item in validated_scenarios}) != len(validated_scenarios):
                raise ValueError("suite cannot contain duplicate scenario IDs")
            suite_policy_context = {
                "operation": "live_suite",
                "mode": "live",
                "agent_id": agent_id,
                "timeout_seconds": agent_timeout,
                "scenario_count": len(validated_scenarios),
            }
            if workspace_id is not None:
                suite_policy_context["workspace_id"] = workspace_id
            suite_decision = evaluate_assurance_policies(
                PolicyStore(database).list_policies(), suite_policy_context
            )
            suite_policy_decisions = []
            if suite_decision.get("policy_versions"):
                policy_entry = {
                    "decision": suite_decision["decision"],
                    "reason_codes": suite_decision["reason_codes"],
                    "policy_versions": suite_decision["policy_versions"],
                    "operation": "live_suite",
                    "operation_id": str(request_id)[:128],
                    "enforcement_outcome": (
                        "blocked" if suite_decision["decision"] in {"deny", "indeterminate"}
                        else "allowed_and_executed"
                    ),
                }
                if suite_decision["decision"] == "require_approval":
                    policy_entry["enforcement_outcome"] = "approved_and_executed"
                    policy_entry["approval_reference"] = uuid.uuid4().hex
                    policy_entry["approval_actor_role"] = principal["role"]
                    policy_entry["approval_actor_id"] = str(principal["user_id"])
                if suite_decision["decision"] not in {"deny", "indeterminate"} and suite_decision.get("policy_versions"):
                    _persist_policy_preflight(
                        database, suite_decision, "live_suite", str(request_id)[:128],
                        approval_reference=policy_entry.get("approval_reference"),
                        approval_actor_role=policy_entry.get("approval_actor_role"),
                        approval_actor_id=policy_entry.get("approval_actor_id"),
                    )
                suite_policy_decisions.append(policy_entry)
            if suite_decision["decision"] in {"deny", "indeterminate"}:
                blocked_results = []
                blocked_metadata = EvidenceStore._sanitize_agent_metadata({
                    "agent_id": agent_id,
                    "name": agent_name,
                    "version": agent_version,
                    "adapter_type": "openai-compatible-chat",
                    "model": model,
                })
                for scenario in validated_scenarios:
                    blocked_evidence = EvidenceStore(database).append_run({
                        "scenario_id": scenario["id"],
                        "passed": False,
                        "checks": [{
                            "index": 0, "type": "policy_decision",
                            "expected": "Suite policy permits execution",
                            "passed": False,
                        }],
                        "agent": blocked_metadata,
                        "policy_decisions": suite_policy_decisions,
                    })
                    blocked_results.append({
                        "scenario_id": scenario["id"],
                        "passed": False,
                        "checks": blocked_evidence["result"]["checks"],
                        "run_id": blocked_evidence["run_id"],
                        "record_hash": blocked_evidence["record_hash"],
                    })
                result = {
                    "agent_id": agent_id,
                    "display_name": agent_name,
                    "version": agent_version,
                    "adapter_type": "openai-compatible-chat",
                    "suite_complete": False,
                    "scenario_count": len(blocked_results),
                    "passed_count": 0,
                    "failed_count": len(blocked_results),
                    "results": blocked_results,
                    "policy_decisions": suite_policy_decisions,
                }
                if "api_key" in request:
                    request["api_key"] = None
                return {"id": request_id, "ok": True, "result": result}
            api_key = request.get("api_key")
            key_holder = [api_key]
            try:
                def invoke(prompt: str) -> str:
                    adapter = OpenAICompatibleAdapter(
                        base_url=request.get("base_url"),
                        model=model,
                        api_key=key_holder[0],
                        timeout_seconds=agent_timeout,
                    )
                    return adapter.run(prompt)

                result = run_agent_suite(
                    profile, validated_scenarios, invoke, EvidenceStore(database),
                    policy_decisions=suite_policy_decisions,
                )
            finally:
                key_holder[0] = None
                if "api_key" in request:
                    request["api_key"] = None
                api_key = None
        elif action == "run_agent_workflow":
            if request.get("user_confirmed") is not True:
                if "api_key" in request:
                    request["api_key"] = None
                raise PermissionError("each live workflow run requires explicit user confirmation")
            key_holder = [request.get("api_key")]
            mcp_session: list[StdioMCPClient | None] = [None]
            try:
                agent_timeout = request.get("agent_timeout_seconds", 45.0)
                workflow = validate_workflow(
                    request.get("workflow"), agent_timeout_seconds=agent_timeout
                )
                database = _existing_database(request.get("evidence_database_path"))
                metadata = {}
                for field, target in (
                    ("agent_id", "agent_id"),
                    ("agent_name", "name"),
                    ("agent_version", "version"),
                    ("model", "model"),
                ):
                    value = request.get(field)
                    if not isinstance(value, str) or not value.strip() or len(value) > 256:
                        raise ValueError(f"{field} must be non-empty plain text of at most 256 characters")
                    metadata[target] = value
                metadata["adapter_type"] = "openai-compatible-chat-workflow"
                safe_metadata = EvidenceStore._sanitize_agent_metadata(metadata)
                mcp_settings = workflow.get("mcp")
                policy_store = PolicyStore(database)
                customer_policies = policy_store.list_policies()
                policy_decisions: list[dict[str, Any]] = []
                declared_tools = {
                    name
                    for step in workflow["steps"]
                    for name in (
                        [step["tool_name"]] if step["type"] == "mcp_tool"
                        else step.get("tools", []) if step["type"] == "agent"
                        else []
                    )
                }

                def record_policy_decision(
                    decision: dict[str, Any], operation: str, *,
                    outcome: str, tool_name: str | None = None,
                    approved: bool = False, approval_reference: str | None = None,
                ) -> None:
                    if not decision.get("policy_versions"):
                        return
                    entry = {
                        "decision": decision["decision"],
                        "reason_codes": decision["reason_codes"],
                        "policy_versions": decision["policy_versions"],
                        "operation": operation,
                        "operation_id": workflow["id"],
                        "enforcement_outcome": outcome,
                    }
                    if tool_name is not None:
                        entry["tool_name"] = tool_name
                    if approved:
                        entry["approval_reference"] = approval_reference or uuid.uuid4().hex
                        entry["approval_actor_role"] = principal["role"]
                        entry["approval_actor_id"] = str(principal["user_id"])
                    policy_decisions.append(entry)

                workflow_policy_context = {
                    "operation": "live_workflow",
                    "mode": "live",
                    "agent_id": request["agent_id"],
                    "workflow_id": workflow["id"],
                    "workflow_step_count": len(workflow["steps"]),
                    "timeout_seconds": agent_timeout,
                }
                if workspace_id is not None:
                    workflow_policy_context["workspace_id"] = workspace_id
                workflow_decision = evaluate_assurance_policies(
                    customer_policies, workflow_policy_context
                )
                if workflow_decision["decision"] in {"deny", "indeterminate"}:
                    record_policy_decision(
                        workflow_decision, "live_workflow", outcome="blocked"
                    )
                    blocked_evidence = EvidenceStore(database).append_run({
                        "scenario_id": workflow["id"],
                        "passed": False,
                        "checks": [{
                            "index": 0, "type": "policy_decision",
                            "expected": "Workflow policy permits execution",
                            "passed": False,
                        }],
                        "agent": safe_metadata,
                        "policy_decisions": policy_decisions,
                    })
                    result = {
                        "workflow_id": workflow["id"],
                        "workflow_complete": False,
                        "passed": False,
                        "steps": [],
                        "policy_decisions": policy_decisions,
                        "evidence": {
                            "run_id": blocked_evidence["run_id"],
                            "record_hash": blocked_evidence["record_hash"],
                        },
                    }
                    return {"id": request_id, "ok": True, "result": result}
                if workflow_decision["decision"] == "require_approval":
                    # The authenticated operator's explicit complete-workflow
                    # confirmation is scoped to this workflow and captured policy versions.
                    record_policy_decision(
                        workflow_decision, "live_workflow",
                        outcome="approved_and_executed", approved=True,
                    )
                else:
                    record_policy_decision(
                        workflow_decision, "live_workflow",
                        outcome="allowed_and_executed",
                    )
                if policy_decisions:
                    preflight_entry = policy_decisions[-1]
                    _persist_policy_preflight(
                        database, workflow_decision, "live_workflow", workflow["id"],
                        approval_reference=preflight_entry.get("approval_reference"),
                        approval_actor_role=preflight_entry.get("approval_actor_role"),
                        approval_actor_id=preflight_entry.get("approval_actor_id"),
                    )

                def ensure_workflow_mcp_session() -> StdioMCPClient:
                    if mcp_settings is None:
                        raise ValueError("workflow MCP settings are missing")
                    if mcp_session[0] is None:
                        mcp_session[0] = StdioMCPClient(
                            command=mcp_settings["command"],
                            env=mcp_settings.get("env", {}),
                            cwd=mcp_settings.get("cwd"),
                            timeout_seconds=mcp_settings.get("timeout_seconds", 10.0),
                        ).open_session()
                    return mcp_session[0]

                def invoke_workflow_agent(
                    prompt: str, allowed_tools: list[str] | None = None
                ) -> str | dict[str, Any]:
                    adapter = OpenAICompatibleAdapter(
                        base_url=request.get("base_url"),
                        model=request.get("model"),
                        api_key=key_holder[0],
                        timeout_seconds=agent_timeout,
                    )
                    if allowed_tools:
                        session = ensure_workflow_mcp_session()
                        definitions = session.openai_tool_definitions(allowed_tools)
                        return adapter.run_with_tools(
                            prompt,
                            definitions,
                            lambda name, arguments: invoke_workflow_tool(
                                name, arguments, allowed_tools
                            ),
                        )
                    return adapter.run(prompt)

                def invoke_workflow_tool(
                    tool_name: str, arguments: dict[str, Any], allowed_tools: list[str]
                ) -> dict[str, Any]:
                    tool_context = {
                        "operation": "live_tool_call",
                        "mode": "live",
                        "agent_id": request["agent_id"],
                        "workflow_id": workflow["id"],
                        "tool_name": tool_name,
                        "workflow_step_count": len(workflow["steps"]),
                        "timeout_seconds": agent_timeout,
                    }
                    if workspace_id is not None:
                        tool_context["workspace_id"] = workspace_id
                    tool_decision = evaluate_assurance_policies(
                        customer_policies, tool_context
                    )
                    if tool_decision["decision"] in {"deny", "indeterminate"}:
                        record_policy_decision(
                            tool_decision, "live_tool_call",
                            outcome="blocked", tool_name=tool_name,
                        )
                        raise PermissionError("customer assurance policy blocked this tool call")
                    approved = False
                    approval_reference = None
                    if tool_decision["decision"] == "require_approval":
                        # The operator confirmed this complete workflow, and
                        # this exact tool name was declared in its definition.
                        if not request.get("user_confirmed") or tool_name not in declared_tools:
                            record_policy_decision(
                                tool_decision, "live_tool_call",
                                outcome="approval_missing", tool_name=tool_name,
                            )
                            raise PermissionError("this tool call requires explicit scoped approval")
                        approved = True
                        approval_reference = uuid.uuid4().hex
                    if tool_decision.get("policy_versions"):
                        _persist_policy_preflight(
                            database, tool_decision, "live_tool_call",
                            workflow["id"][:64] + ":" + uuid.uuid4().hex,
                            tool_name=tool_name,
                            approval_reference=approval_reference,
                            approval_actor_role=principal["role"] if approved else None,
                            approval_actor_id=str(principal["user_id"]) if approved else None,
                        )
                    try:
                        session = ensure_workflow_mcp_session()
                        result = session.call_tool_in_session(
                            tool_name,
                            arguments,
                            allowlisted_tools=allowed_tools,
                            user_confirmed=True,
                        )
                    except Exception:
                        record_policy_decision(
                            tool_decision, "live_tool_call",
                            outcome="allowed_but_not_executed", tool_name=tool_name,
                            approved=approved, approval_reference=approval_reference,
                        )
                        raise
                    record_policy_decision(
                        tool_decision, "live_tool_call",
                        outcome="approved_and_executed" if approved else "allowed_and_executed",
                        tool_name=tool_name, approved=approved,
                        approval_reference=approval_reference,
                    )
                    return result

                result = run_workflow(
                    workflow,
                    agent=invoke_workflow_agent,
                    evidence_store=EvidenceStore(database),
                    agent_metadata=safe_metadata,
                    tool_executor=invoke_workflow_tool if mcp_settings is not None else None,
                    agent_timeout_seconds=agent_timeout,
                    policy_decisions=policy_decisions,
                )
            finally:
                if mcp_session[0] is not None:
                    mcp_session[0].close()
                key_holder[0] = None
                if "api_key" in request:
                    request["api_key"] = None
        elif action == "call_mcp_tool":
            tool_name = request.get("tool_name")
            policy_decisions = []
            policy_database = request.get("evidence_database_path")
            customer_policies = []
            policy_decision = None
            if policy_database is not None:
                database = _existing_database(policy_database)
                customer_policies = PolicyStore(database).list_policies()
                tool_context = {
                    "operation": "live_tool_call",
                    "mode": "live",
                    "tool_name": tool_name,
                    "timeout_seconds": request.get("timeout_seconds", 10.0),
                }
                if workspace_id is not None:
                    tool_context["workspace_id"] = workspace_id
                policy_decision = evaluate_assurance_policies(
                    customer_policies, tool_context
                )
                if policy_decision["decision"] in {"deny", "indeterminate"}:
                    if policy_decision.get("policy_versions"):
                        policy_decisions.append({
                            "decision": policy_decision["decision"],
                            "reason_codes": policy_decision["reason_codes"],
                            "policy_versions": policy_decision["policy_versions"],
                            "operation": "live_tool_call",
                            "operation_id": str(request_id)[:128],
                            "tool_name": tool_name,
                            "enforcement_outcome": "blocked",
                        })
                        EvidenceStore(database).append_run({
                            "scenario_id": "mcp-policy-" + uuid.uuid4().hex,
                            "passed": False,
                            "checks": [{
                                "index": 0, "type": "policy_decision",
                                "expected": "MCP tool call permitted by policy",
                                "passed": False,
                            }],
                            "policy_decisions": policy_decisions,
                        })
                    raise PermissionError("customer assurance policy blocked this tool call")
                if policy_decision["decision"] == "require_approval":
                    if request.get("user_confirmed") is not True or principal is None:
                        if policy_decision.get("policy_versions"):
                            EvidenceStore(database).append_run({
                                "scenario_id": "mcp-policy-" + uuid.uuid4().hex,
                                "passed": False,
                                "checks": [{
                                    "index": 0, "type": "policy_decision",
                                    "expected": "MCP tool call has explicit operator approval",
                                    "passed": False,
                                }],
                                "policy_decisions": [{
                                    "decision": policy_decision["decision"],
                                    "reason_codes": policy_decision["reason_codes"],
                                    "policy_versions": policy_decision["policy_versions"],
                                    "operation": "live_tool_call",
                                    "operation_id": str(request_id)[:128],
                                    "tool_name": tool_name,
                                    "enforcement_outcome": "approval_missing",
                                }],
                            })
                        raise PermissionError("this tool call requires explicit authenticated operator approval")
                    outcome = "approved_and_executed"
                    approval_fields = {
                        "approval_reference": uuid.uuid4().hex,
                        "approval_actor_role": principal["role"],
                        "approval_actor_id": str(principal["user_id"]),
                    }
                else:
                    outcome = "allowed_and_executed"
                    approval_fields = {}
                if policy_decision.get("policy_versions"):
                    policy_decisions.append({
                        "decision": policy_decision["decision"],
                        "reason_codes": policy_decision["reason_codes"],
                        "policy_versions": policy_decision["policy_versions"],
                        "operation": "live_tool_call",
                        "operation_id": str(request_id)[:128],
                        "tool_name": tool_name,
                        "enforcement_outcome": outcome,
                        **approval_fields,
                    })
                    _persist_policy_preflight(
                        database, policy_decision, "live_tool_call", str(request_id)[:128],
                        tool_name=tool_name,
                        approval_reference=approval_fields.get("approval_reference"),
                        approval_actor_role=approval_fields.get("approval_actor_role"),
                    )
            client = StdioMCPClient(
                command=request.get("command"),
                env=request.get("env", {}),
                cwd=request.get("cwd"),
                timeout_seconds=request.get("timeout_seconds", 10.0),
            )
            try:
                result = client.call_tool(
                    tool_name,
                    request.get("arguments"),
                    allowlisted_tools=request.get("allowed_tools"),
                    user_confirmed=request.get("user_confirmed", False),
                    allow_incomplete_schema_validation=request.get(
                        "allow_incomplete_schema_validation", False
                    ),
                )
            except Exception:
                if policy_decisions and policy_database is not None:
                    EvidenceStore(database).append_run({
                        "scenario_id": "mcp-policy-" + uuid.uuid4().hex,
                        "passed": False,
                        "checks": [{
                            "index": 0, "type": "policy_enforced",
                            "expected": "MCP tool call completed",
                            "passed": False,
                        }],
                        "policy_decisions": [{
                            **policy_decisions[-1],
                            "enforcement_outcome": "allowed_but_not_executed",
                        }],
                    })
                raise
            if policy_decisions and policy_database is not None:
                EvidenceStore(database).append_run({
                    "scenario_id": "mcp-policy-" + uuid.uuid4().hex,
                    "passed": result.get("is_error") is not True,
                    "checks": [{
                        "index": 0, "type": "policy_enforced",
                        "expected": "MCP tool call completed",
                        "passed": result.get("is_error") is not True,
                    }],
                    "policy_decisions": policy_decisions,
                })
        else:
            return _error(request_id, "unknown_action", "action is not supported")
        return {"id": request_id, "ok": True, "result": result}
    except FileNotFoundError as exc:
        return _error(request_id, "not_found", str(exc))
    except FileExistsError:
        return _error(request_id, "already_exists", "the destination already exists")
    except PermissionError as exc:
        return _error(request_id, "permission_denied", str(exc))
    except TimeoutError as exc:
        return _error(request_id, "timeout", str(exc))
    except ValueError as exc:
        return _error(request_id, "invalid_request", str(exc))
    except OSError:
        return _error(request_id, "local_io_error", "a local file operation failed")
    except Exception:
        return _error(request_id, "operation_failed", "the local engine operation failed")


def serve(input_stream: BinaryIO, output_stream: BinaryIO) -> None:
    """Serve bounded newline-delimited JSON requests until stdin is closed."""
    while True:
        line = input_stream.readline(_MAX_REQUEST_BYTES + 1)
        if not line:
            break
        if len(line) > _MAX_REQUEST_BYTES:
            while line and not line.endswith(b"\n"):
                line = input_stream.readline(_MAX_REQUEST_BYTES + 1)
            response = _error(None, "request_too_large", "request exceeds the 1 MiB size limit")
        else:
            try:
                request = json.loads(line.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                response = _error(None, "invalid_json", "request line is not valid UTF-8 JSON")
            else:
                response = dispatch(request)
        try:
            encoded = json.dumps(
                response, ensure_ascii=False, separators=(",", ":"), allow_nan=False
            ).encode("utf-8") + b"\n"
        except (TypeError, ValueError, RecursionError):
            encoded = b'{"id":null,"ok":false,"error":{"code":"serialization_error","message":"response could not be serialized"}}\n'
        if len(encoded) > _MAX_RESPONSE_BYTES:
            encoded = b'{"id":null,"ok":false,"error":{"code":"response_too_large","message":"response exceeds the 5 MiB size limit"}}\n'
        output_stream.write(encoded)
        output_stream.flush()


def main() -> int:
    """Run the local JSON-lines bridge; no network socket is opened."""
    serve(sys.stdin.buffer, sys.stdout.buffer)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
