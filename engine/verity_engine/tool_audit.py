"""Deterministic policy checks for tool names retained from imported traces."""

from __future__ import annotations

import re
from typing import Any

_TOOL_NAME = re.compile(r"^[A-Za-z0-9_.:/-]{1,128}$")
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
    if not isinstance(allowed_tools, (set, frozenset, list, tuple)):
        raise ValueError("allowed_tools must be an explicit set, list, or tuple")
    if any(
        not isinstance(name, str) or not _TOOL_NAME.fullmatch(name)
        for name in allowed_tools
    ):
        raise ValueError("allowed_tools contains an invalid tool name")

    allowlist = set(allowed_tools)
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
        if not isinstance(tool_name, str) or not _TOOL_NAME.fullmatch(tool_name):
            raise ValueError(f"trace spans[{index}].tool_name is invalid")
        observed_calls += 1
        observed_names.append(tool_name)
        if tool_name not in allowlist:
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
