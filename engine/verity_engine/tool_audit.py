"""Deterministic policy checks for tool names retained from imported traces."""

from __future__ import annotations

from .policy import evaluate_tool_allowlist, validate_tool_allowlist, validate_tool_name
from typing import Any

_TOOL_OPERATIONS = {"tools/call", "execute_tool", "tool_call", "tool.invoke"}


def evaluate_tool_usage_policy(
    trace: dict[str, Any],
    *,
    allowed_tools: Any,
) -> dict[str, Any]:
    """Compare opt-in observed tool names against an explicit allowlist.

    This audits only tool metadata present in the imported trace. Missing
    metadata is indeterminate unless a span explicitly identifies a tool-call
    operation but omits the tool name, which is reported as a violation.
    """
    if not isinstance(trace, dict) or not isinstance(trace.get("spans"), list):
        raise ValueError("trace must contain a spans list")
    allowlist = validate_tool_allowlist(allowed_tools)
    violations = []
    observed_names = []
    observed_calls = 0
    for index, span in enumerate(trace["spans"]):
        if not isinstance(span, dict):
            raise ValueError(f"trace spans[{index}] must be an object")
        tool_name = span.get("tool_name")
        operation_name = span.get("operation_name")
        span_id = span.get("span_id")
        if span_id is not None and (
            not isinstance(span_id, str) or len(span_id) > 64
        ):
            raise ValueError(f"trace spans[{index}].span_id is invalid")
        if operation_name is not None and (
            not isinstance(operation_name, str) or len(operation_name) > 128
        ):
            raise ValueError(f"trace spans[{index}].operation_name is invalid")
        is_tool_operation = (
            isinstance(operation_name, str)
            and operation_name.casefold() in _TOOL_OPERATIONS
        )
        if tool_name is None:
            if is_tool_operation:
                observed_calls += 1
                violations.append({
                    "span_id": span_id,
                    "tool_name": None,
                    "reason": "tool_name_missing",
                })
            continue
        try:\n            validate_tool_name(tool_name)\n        except ValueError as exc:\n            raise ValueError(f"trace spans[{index}].tool_name is invalid") from exc
            raise ValueError(f"trace spans[{index}].tool_name is invalid")
        observed_calls += 1
        observed_names.append(tool_name)
        decision = evaluate_tool_allowlist(tool_name, allowlist)
        if decision["decision"] != "allow":
            violations.append({
                "span_id": span_id,
                "tool_name": tool_name,
                "reason": "tool_not_allowlisted",
            })

    if observed_calls == 0:
        status = "indeterminate"
        passed = None
    elif violations:
        status = "fail"
        passed = False
    else:
        status = "pass"
        passed = True
    return {
        "policy_version": 1,
        "status": status,
        "passed": passed,
        "observed_tool_calls": observed_calls,
        "observed_tool_names": observed_names,
        "allowed_tools": sorted(allowlist),
        "violations": violations,
    }
