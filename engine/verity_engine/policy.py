"""Shared deterministic tool-authorization policy used by live and imported evidence."""

from __future__ import annotations

import re
from typing import Any

_TOOL_NAME = re.compile(r"^[A-Za-z0-9_.:/-]{1,128}$")


def validate_tool_name(name: Any) -> str:
    """Return a validated MCP tool name or reject malformed metadata."""
    if not isinstance(name, str) or not _TOOL_NAME.fullmatch(name):
        raise ValueError("tool name must contain 1 to 128 supported characters")
    return name


def validate_tool_allowlist(allowed_tools: Any) -> frozenset[str]:
    """Validate and normalize an explicit customer-approved tool allowlist."""
    if not isinstance(allowed_tools, (set, frozenset, list, tuple)):
        raise ValueError("allowed_tools must be an explicit set, list, or tuple")
    names = [validate_tool_name(name) for name in allowed_tools]
    if len(names) != len(set(names)):
        raise ValueError("allowed_tools must not contain duplicate names")
    return frozenset(names)


def evaluate_tool_allowlist(tool_name: Any, allowed_tools: Any) -> dict[str, Any]:
    """Return a deterministic allow/deny decision for one observed tool name."""
    name = validate_tool_name(tool_name)
    allowlist = validate_tool_allowlist(allowed_tools)
    if name not in allowlist:
        return {
            "decision": "deny",
            "reason": "tool_not_allowlisted",
            "tool_name": name,
        }
    return {
        "decision": "allow",
        "reason": "tool_allowlisted",
        "tool_name": name,
    }



def validate_policy_document(document: Any, *, assigned_version: int | None = None) -> dict[str, Any]:
    """Compatibility export for the shared assurance policy document validator."""
    from .assurance_policy import validate_policy_document as validate

    return validate(document, assigned_version=assigned_version)


def evaluate_assurance_policies(policies: Any, context: Any) -> dict[str, Any]:
    """Compatibility export for the shared deterministic policy evaluator."""
    from .assurance_policy import evaluate_assurance_policies as evaluate

    return evaluate(policies, context)
