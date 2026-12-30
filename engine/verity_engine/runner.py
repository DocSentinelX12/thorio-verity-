"""Deterministic scenario runner for customer-controlled agent tests."""

from collections.abc import Callable
from typing import Any

_SUPPORTED_CHECKS = {"equals", "contains", "not_contains", "starts_with", "ends_with"}


def run_scenario(scenario: dict[str, Any], agent: Callable[[str], str]) -> dict[str, Any]:
    """Validate and run one deterministic scenario through an explicit adapter."""
    if not isinstance(scenario, dict):
        raise ValueError("scenario must be an object")
    unexpected_fields = set(scenario) - {"id", "input", "checks"}
    if unexpected_fields:
        raise ValueError(f"unsupported scenario fields: {sorted(unexpected_fields)!r}")
    scenario_id = scenario.get("id")
    prompt = scenario.get("input")
    checks = scenario.get("checks")
    if not isinstance(scenario_id, str) or not scenario_id.strip():
        raise ValueError("scenario.id must be a non-empty string")
    if not isinstance(prompt, str):
        raise ValueError("scenario.input must be a string")
    if not isinstance(checks, list) or not checks:
        raise ValueError("scenario.checks must be a non-empty list")

    validated_checks = []
    for index, check in enumerate(checks):
        if not isinstance(check, dict):
            raise ValueError(f"checks[{index}] must be an object")
        unexpected_check_fields = set(check) - {"type", "value"}
        if unexpected_check_fields:
            raise ValueError(f"checks[{index}] has unsupported fields: {sorted(unexpected_check_fields)!r}")
        check_type = check.get("type")
        expected = check.get("value")
        if not isinstance(check_type, str) or check_type not in _SUPPORTED_CHECKS:
            raise ValueError(f"unsupported check type: {check_type!r}")
        if not isinstance(expected, str):
            raise ValueError(f"checks[{index}].value must be a string")
        validated_checks.append((index, check_type, expected))

    # Validate the complete scenario before invoking an adapter that may have side effects.
    response = agent(prompt)
    if not isinstance(response, str):
        raise ValueError("agent adapter must return a string response")

    results = []
    normalized_response = response.casefold()
    for index, check_type, expected in validated_checks:
        normalized_expected = expected.casefold()
        if check_type == "equals":
            passed = normalized_response == normalized_expected
        elif check_type == "contains":
            passed = normalized_expected in normalized_response
        elif check_type == "not_contains":
            passed = normalized_expected not in normalized_response
        elif check_type == "starts_with":
            passed = normalized_response.startswith(normalized_expected)
        else:  # ends_with
            passed = normalized_response.endswith(normalized_expected)
        results.append({
            "index": index,
            "type": check_type,
            "expected": expected,
            "passed": passed,
        })

    return {
        "scenario_id": scenario_id,
        "passed": all(item["passed"] for item in results),
        "checks": results,
        "response": response,
    }
