"""Deterministic, customer-local assurance policy validation and evaluation."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from typing import Any

from .policy import validate_tool_allowlist

_POLICY_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
_SCOPE_FIELDS = {"workspace_id", "agent_id", "workflow_id"}
_CONTEXT_FIELDS = {"operation", "mode", "tool_name", "agent_id", "workflow_id", "workflow_step_count", "timeout_seconds", "scenario_count"}
_BUSINESS_OPERATORS = {
    "equals", "not_equals", "in", "not_in",
    "less_than", "less_than_or_equal", "greater_than", "greater_than_or_equal",
}
_APPROVAL_OPERATIONS = {"live_workflow", "live_tool_call", "live_scenario", "live_suite"}
_SUPPORTED_OPERATIONS = _APPROVAL_OPERATIONS | {"tool_call"}
_MAX_RULES = 100
_MAX_POLICIES = 100


def _plain_text(value: Any, field: str, maximum: int) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > maximum
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
    ):
        raise ValueError(f"{field} must be bounded non-empty plain text")
    return value.strip()


def _validate_business_value(field: str, operator: str, value: Any) -> Any:
    numeric_field = field in {"workflow_step_count", "timeout_seconds", "scenario_count"}
    ordered = operator in {
        "less_than", "less_than_or_equal", "greater_than", "greater_than_or_equal"
    }

    def valid_scalar(item: Any) -> bool:
        if numeric_field:
            if isinstance(item, bool) or not isinstance(item, (int, float)):
                return False
            try:
                return math.isfinite(item)
            except OverflowError:
                return False
        return isinstance(item, str)

    if ordered and not numeric_field:
        raise ValueError("ordered business constraints require a numeric context field")
    if operator in {"in", "not_in"}:
        if not isinstance(value, list) or not value or len(value) > 100:
            raise ValueError("membership business constraints require a non-empty list")
        if not all(valid_scalar(item) for item in value):
            raise ValueError("business constraint values must match the selected context field type")
        return list(value)
    if not valid_scalar(value):
        raise ValueError("business constraint value must match the selected context field type")
    return value


def validate_policy_document(
    document: Any, *, assigned_version: int | None = None
) -> dict[str, Any]:
    """Validate and normalize one supported, deterministic policy document."""
    if not isinstance(document, dict):
        raise ValueError("policy document must be an object")
    allowed_fields = {
        "policy_id", "version", "name", "description", "enabled", "scope", "rules"
    }
    if set(document) - allowed_fields:
        raise ValueError("policy document contains unsupported fields")

    policy_id = document.get("policy_id")
    if not isinstance(policy_id, str) or not _POLICY_ID.fullmatch(policy_id):
        raise ValueError("policy_id must contain 1 to 128 supported characters")

    version = assigned_version if assigned_version is not None else document.get("version")
    if type(version) is not int or version < 1:
        raise ValueError("policy version must be a positive integer")
    if assigned_version is not None and "version" in document and document["version"] != assigned_version:
        raise ValueError("policy version does not match the next available version")

    name = _plain_text(document.get("name"), "policy name", 120)
    description = document.get("description", "")
    if not isinstance(description, str) or len(description) > 500:
        raise ValueError("policy description must be text of at most 500 characters")
    if any(ord(char) < 32 and char not in "\n\t" for char in description):
        raise ValueError("policy description contains control characters")

    enabled = document.get("enabled")
    if type(enabled) is not bool:
        raise ValueError("policy enabled must be a boolean")

    scope = document.get("scope", {})
    if not isinstance(scope, dict) or set(scope) - _SCOPE_FIELDS:
        raise ValueError("policy scope contains unsupported fields")
    safe_scope = {
        field: _plain_text(value, f"policy scope {field}", 128)
        for field, value in scope.items()
    }

    rules = document.get("rules")
    if not isinstance(rules, list) or not 1 <= len(rules) <= _MAX_RULES:
        raise ValueError("policy rules must contain between 1 and 100 entries")
    safe_rules: list[dict[str, Any]] = []
    for index, rule in enumerate(rules):
        if not isinstance(rule, dict) or not isinstance(rule.get("type"), str):
            raise ValueError(f"policy rules[{index}] must be an object with a type")
        kind = rule["type"]
        if kind == "tool_allowlist":
            if set(rule) != {"type", "allowed_tools"}:
                raise ValueError(f"policy rules[{index}] has unsupported tool allowlist fields")
            try:
                names = validate_tool_allowlist(rule["allowed_tools"])
            except ValueError as exc:
                raise ValueError(f"policy rules[{index}] has an invalid tool allowlist") from exc
            if not names:
                raise ValueError("tool allowlist must not be empty")
            safe_rules.append({"type": kind, "allowed_tools": sorted(names)})
        elif kind == "approval_required":
            if (set(rule) != {"type", "operation"} or not isinstance(rule.get("operation"), str) or rule.get("operation") not in _APPROVAL_OPERATIONS):
                raise ValueError(f"policy rules[{index}] has an unsupported approval operation")
            safe_rules.append({"type": kind, "operation": rule["operation"]})
        elif kind == "business_constraint":
            if set(rule) != {"type", "field", "operator", "value"}:
                raise ValueError(f"policy rules[{index}] has unsupported business constraint fields")
            field, operator = rule.get("field"), rule.get("operator")
            if not isinstance(field, str) or field not in _CONTEXT_FIELDS or not isinstance(operator, str) or operator not in _BUSINESS_OPERATORS:
                raise ValueError(f"policy rules[{index}] has an unsupported business constraint")
            value = _validate_business_value(field, operator, rule.get("value"))
            safe_rules.append({
                "type": kind, "field": field, "operator": operator, "value": value,
            })
        elif kind == "execution_restriction":
            if set(rule) != {"type", "allow_live"} or type(rule.get("allow_live")) is not bool:
                raise ValueError(f"policy rules[{index}] requires a boolean allow_live value")
            safe_rules.append({"type": kind, "allow_live": rule["allow_live"]})
        else:
            raise ValueError(f"policy rules[{index}] has an unsupported rule type")

    normalized = {
        "policy_id": policy_id,
        "version": version,
        "name": name,
        "description": description,
        "enabled": enabled,
        "scope": safe_scope,
        "rules": safe_rules,
    }
    return normalized


def _same_type(left: Any, right: Any) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right)
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return True
    return type(left) is type(right)


def _business_constraint(rule: Mapping[str, Any], context: Mapping[str, Any]) -> str:
    field = rule["field"]
    if field not in context:
        return "indeterminate"
    actual = context[field]
    expected = rule["value"]
    operator = rule["operator"]
    numeric_field = field in {"workflow_step_count", "timeout_seconds", "scenario_count"}
    if numeric_field:
        if isinstance(actual, bool) or not isinstance(actual, (int, float)):
            return "indeterminate"
        try:
            if not math.isfinite(actual):
                return "indeterminate"
        except OverflowError:
            return "indeterminate"
    elif not isinstance(actual, str):
        return "indeterminate"
    if operator in {"in", "not_in"}:
        if not all(_same_type(actual, item) for item in expected):
            return "indeterminate"
        matched = actual in expected
        passed = matched if operator == "in" else not matched
    else:
        if not _same_type(actual, expected):
            return "indeterminate"
        if operator == "equals":
            passed = actual == expected
        elif operator == "not_equals":
            passed = actual != expected
        elif operator == "less_than":
            passed = actual < expected
        elif operator == "less_than_or_equal":
            passed = actual <= expected
        elif operator == "greater_than":
            passed = actual > expected
        else:
            passed = actual >= expected
    return "allow" if passed else "deny"


def evaluate_assurance_policies(
    policies: Any, context: Any
) -> dict[str, Any]:
    """Evaluate applicable policies and return a sanitized deterministic decision.

    This is an additional policy gate, not a replacement for account,
    workspace, operator-confirmation, or explicit MCP tool authorization.
    """
    if not isinstance(policies, (list, tuple)) or len(policies) > _MAX_POLICIES:
        raise ValueError("policies must be a list or tuple of at most 100 entries")
    if not isinstance(context, Mapping):
        raise ValueError("policy context must be an object")

    normalized_policies = [validate_policy_document(policy) for policy in policies]
    enabled_policies = [policy for policy in normalized_policies if policy["enabled"]]
    if not enabled_policies:
        return {
            "decision": "allow",
            "reason_codes": ["no_applicable_policy"],
            "policy_versions": [],
            "explanation": "No additional customer policy applies; existing authorization gates remain required.",
        }

    operation = context.get("operation")
    mode = context.get("mode")
    if (
        not isinstance(operation, str) or operation not in _SUPPORTED_OPERATIONS
        or not isinstance(mode, str) or mode not in {"live", "simulation"}
    ):
        return {
            "decision": "indeterminate",
            "reason_codes": ["execution_context_invalid"],
            "policy_versions": [
                {"policy_id": policy["policy_id"], "version": policy["version"]}
                for policy in enabled_policies
            ],
            "explanation": "Required operation or execution-mode context is missing or invalid.",
        }

    applicable: list[dict[str, Any]] = []
    scope_indeterminate: list[dict[str, Any]] = []
    for policy in enabled_policies:
        scope_matches = True
        missing_scope_context = False
        for field, expected in policy["scope"].items():
            if field not in context:
                missing_scope_context = True
                scope_matches = False
                break
            if context[field] != expected:
                scope_matches = False
                break
        if missing_scope_context:
            scope_indeterminate.append(policy)
        elif scope_matches:
            applicable.append(policy)

    if not applicable and not scope_indeterminate:
        return {
            "decision": "allow",
            "reason_codes": ["no_applicable_policy"],
            "policy_versions": [],
            "explanation": "No additional customer policy applies; existing authorization gates remain required.",
        }

    outcomes: list[str] = ["indeterminate"] if scope_indeterminate else []
    reasons: list[str] = ["policy_scope_context_missing"] if scope_indeterminate else []
    versions = [
        {"policy_id": p["policy_id"], "version": p["version"]}
        for p in scope_indeterminate + applicable
    ]
    for policy in applicable:
        for rule in policy["rules"]:
            kind = rule["type"]
            if kind == "tool_allowlist":
                if operation not in {"tool_call", "live_tool_call"}:
                    continue
                tool_name = context.get("tool_name")
                if not isinstance(tool_name, str):
                    outcomes.append("indeterminate")
                    reasons.append("tool_name_context_missing")
                elif tool_name not in rule["allowed_tools"]:
                    outcomes.append("deny")
                    reasons.append("tool_not_allowlisted")
                else:
                    reasons.append("tool_allowlisted")
            elif kind == "approval_required":
                if operation == rule["operation"]:
                    outcomes.append("require_approval")
                    reasons.append("approval_required")
            elif kind == "business_constraint":
                outcome = _business_constraint(rule, context)
                outcomes.append(outcome)
                reasons.append({
                    "allow": "business_constraint_satisfied",
                    "deny": "business_constraint_violated",
                    "indeterminate": "business_constraint_context_invalid",
                }[outcome])
            elif kind == "execution_restriction":
                mode = context.get("mode")
                if operation in _APPROVAL_OPERATIONS and mode not in {"live", "simulation"}:
                    outcomes.append("indeterminate")
                    reasons.append("execution_mode_context_missing")
                elif mode == "live" and not rule["allow_live"]:
                    outcomes.append("deny")
                    reasons.append("live_execution_prohibited")

    if "deny" in outcomes:
        decision = "deny"
    elif "indeterminate" in outcomes:
        decision = "indeterminate"
    elif "require_approval" in outcomes:
        decision = "require_approval"
    else:
        decision = "allow"
    if not reasons:
        reasons.append("no_restrictive_rule_triggered")
    return {
        "decision": decision,
        "reason_codes": sorted(set(reasons)),
        "policy_versions": versions,
        "explanation": {
            "allow": "All applicable policy rules permit this operation; existing authorization gates remain required.",
            "deny": "An applicable customer policy prohibits this operation.",
            "require_approval": "An applicable customer policy requires explicit operator approval.",
            "indeterminate": "The operation cannot be authorized because required policy context is unavailable or invalid.",
        }[decision],
    }
