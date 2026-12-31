"""Unified, bounded workflow execution for the Thorio Verity product.

Workflows use the same customer-controlled agent adapters, MCP authorization
boundary, and EvidenceStore as the existing desktop product.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from typing import Any

from .evidence_store import EvidenceStore

_CHECK_TYPES = {"equals", "contains", "not_contains", "starts_with", "ends_with"}
_TEMPLATE = re.compile(r"\{\{([A-Za-z0-9_-]{1,80})\}\}")


def validate_workflow(workflow: Any) -> dict[str, Any]:
    """Validate the complete bounded workflow before any adapter is invoked."""
    if not isinstance(workflow, dict) or set(workflow) - {"id", "steps", "mcp"}:
        raise ValueError("workflow must contain only id, steps, and optional mcp settings")
    workflow_id = workflow.get("id")
    steps = workflow.get("steps")
    if not isinstance(workflow_id, str) or not workflow_id.strip() or len(workflow_id) > 128:
        raise ValueError("workflow.id must be bounded non-empty text")
    if not isinstance(steps, list) or not 1 <= len(steps) <= 50:
        raise ValueError("workflow.steps must contain between 1 and 50 steps")

    identifiers: set[str] = set()
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            raise ValueError(f"workflow.steps[{index}] must be an object")
        step_id = step.get("id")
        kind = step.get("type")
        if not isinstance(step_id, str) or not step_id.strip() or len(step_id) > 80:
            raise ValueError(f"workflow.steps[{index}].id must be bounded non-empty text")
        if step_id in identifiers:
            raise ValueError("workflow step IDs must be unique")
        identifiers.add(step_id)
        if kind == "agent":
            allowed = {"id", "type", "input", "checks", "next", "max_attempts"}
            if set(step) - allowed or not isinstance(step.get("input"), str):
                raise ValueError(f"agent step {step_id} has unsupported fields or missing input")
            checks = step.get("checks", [])
            if not isinstance(checks, list) or not checks:
                raise ValueError(f"agent step {step_id}.checks must be a non-empty list")
            for check in checks:
                _validate_check(check, step_id)
            attempts = step.get("max_attempts", 1)
            if type(attempts) is not int or not 1 <= attempts <= 3:
                raise ValueError("agent max_attempts must be an integer from 1 to 3")
        elif kind == "mcp_tool":
            allowed = {"id", "type", "tool_name", "arguments", "allowed_tools", "checks", "next"}
            if set(step) - allowed:
                raise ValueError(f"MCP step {step_id} contains unsupported fields")
            if not isinstance(step.get("tool_name"), str) or not step["tool_name"].strip():
                raise ValueError(f"MCP step {step_id} requires tool_name")
            if not isinstance(step.get("arguments"), dict):
                raise ValueError(f"MCP step {step_id}.arguments must be an object")
            allowed_tools = step.get("allowed_tools")
            if not isinstance(allowed_tools, list) or step["tool_name"] not in allowed_tools:
                raise ValueError(f"MCP step {step_id} must explicitly allowlist its tool")
            checks = step.get("checks")
            if not isinstance(checks, list) or not checks:
                raise ValueError(f"MCP step {step_id}.checks must be a non-empty list")
            for check in checks:
                _validate_check(check, step_id)
        elif kind == "branch":
            allowed = {"id", "type", "source", "check", "on_pass", "on_fail"}
            if set(step) - allowed or not isinstance(step.get("source"), str):
                raise ValueError(f"branch step {step_id} has unsupported fields or missing source")
            _validate_check(step.get("check"), step_id)
            if not isinstance(step.get("on_pass"), str) or not isinstance(step.get("on_fail"), str):
                raise ValueError(f"branch step {step_id} requires on_pass and on_fail targets")
        elif kind == "end":
            allowed = {"id", "type"}
            if set(step) - allowed:
                raise ValueError(f"end step {step_id} contains unsupported fields")
        else:
            raise ValueError(f"workflow step {step_id} has unsupported type")

        if kind in {"agent", "mcp_tool"}:
            target = step.get("next")
            if not isinstance(target, str) or not target:
                raise ValueError(f"step {step_id}.next must name the next step")
    by_id = {step["id"]: step for step in steps}
    for step in steps:
        kind = step["type"]
        targets = (
            [step.get("next")] if kind in {"agent", "mcp_tool"}
            else [step["on_pass"], step["on_fail"]] if kind == "branch"
            else []
        )
        for target in targets:
            if target is not None and target not in by_id:
                raise ValueError(f"workflow step {step['id']} references an unknown target")
        if kind == "branch":
            source_step = by_id.get(step["source"])
            if (
                source_step is None
                or source_step["type"] not in {"agent", "mcp_tool"}
                or source_step.get("next") != step["id"]
            ):
                raise ValueError(f"branch step {step['id']} must follow its output-producing source step")

    # Reject cycles, unreachable steps, and paths that can stop without reaching
    # an explicit end node before any live agent or tool is invoked.
    visiting: set[str] = set()
    completed: set[str] = set()

    def visit(step_id: str) -> None:
        if step_id in visiting:
            raise ValueError("workflow graph must not contain cycles")
        if step_id in completed:
            return
        visiting.add(step_id)
        node = by_id[step_id]
        node_kind = node["type"]
        targets = (
            [node["next"]] if node_kind in {"agent", "mcp_tool"}
            else [node["on_pass"], node["on_fail"]] if node_kind == "branch"
            else []
        )
        if node_kind != "end" and not targets:
            raise ValueError(f"workflow path from {step_id} does not reach an end step")
        if node_kind == "end":
            completed.add(step_id)
            visiting.remove(step_id)
            return
        for target in targets:
            visit(target)
        completed.add(step_id)
        visiting.remove(step_id)

    visit(steps[0]["id"])
    if completed != identifiers:
        raise ValueError("workflow contains steps that cannot be reached from its first step")
    mcp = workflow.get("mcp")
    if mcp is not None:
        if not isinstance(mcp, dict) or set(mcp) - {"command", "env", "cwd", "timeout_seconds"}:
            raise ValueError("workflow.mcp contains unsupported connection settings")
        if not isinstance(mcp.get("command"), list) or not mcp["command"]:
            raise ValueError("workflow.mcp.command must be an executable argument list")
        if "env" in mcp and not isinstance(mcp["env"], dict):
            raise ValueError("workflow.mcp.env must be an object")
    if any(step["type"] == "mcp_tool" for step in steps) and mcp is None:
        raise ValueError("MCP workflow steps require workflow.mcp connection settings")
    return workflow


def _validate_check(check: Any, step_id: str) -> None:
    if not isinstance(check, dict) or set(check) != {"type", "value"}:
        raise ValueError(f"step {step_id} check must contain exactly type and value")
    if check["type"] not in _CHECK_TYPES or not isinstance(check["value"], str):
        raise ValueError(f"step {step_id} has an unsupported check")


def _check_response(response: str, check: dict[str, str]) -> bool:
    actual = response.casefold()
    expected = check["value"].casefold()
    kind = check["type"]
    if kind == "equals":
        return actual == expected
    if kind == "contains":
        return expected in actual
    if kind == "not_contains":
        return expected not in actual
    if kind == "starts_with":
        return actual.startswith(expected)
    return actual.endswith(expected)


def _render_input(template: str, outputs: Mapping[str, str]) -> str:
    def replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in outputs:
            raise ValueError("workflow input references a step that has not produced output")
        return outputs[key]
    rendered = _TEMPLATE.sub(replace, template)
    if len(rendered.encode("utf-8")) > 512 * 1024:
        raise ValueError("rendered workflow input exceeds the 512 KiB limit")
    return rendered


def run_workflow(
    workflow: dict[str, Any],
    *,
    agent: Callable[[str], str],
    evidence_store: EvidenceStore,
    agent_metadata: dict[str, str],
    tool_executor: Callable[[str, dict[str, Any], list[str]], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Execute one workflow and append one sanitized record to the shared store."""
    validate_workflow(workflow)
    by_id = {step["id"]: step for step in workflow["steps"]}
    current = workflow["steps"][0]["id"]
    outputs: dict[str, str] = {}
    visited: set[str] = set()
    events: list[dict[str, Any]] = []
    evidence_checks: list[dict[str, Any]] = []
    passed = True
    complete = False

    while current is not None:
        if current in visited:
            raise ValueError("workflow contains a cycle; execution was stopped")
        if len(visited) >= 50:
            raise ValueError("workflow exceeded the 50-step execution limit")
        visited.add(current)
        step = by_id[current]
        kind = step["type"]
        event: dict[str, Any] = {"step_id": current, "type": kind, "status": "passed"}
        if kind == "agent":
            prompt = _render_input(step["input"], outputs)
            response = ""
            attempts = step.get("max_attempts", 1)
            error = False
            for attempt in range(1, attempts + 1):
                try:
                    response = agent(prompt)
                    if not isinstance(response, str):
                        raise ValueError("agent adapter returned a non-text response")
                    error = False
                    break
                except Exception:
                    error = True
                    if attempt == attempts:
                        break
            event["attempts"] = attempt
            if error:
                event["status"] = "failed"
                passed = False
                evidence_checks.append({
                    "index": len(evidence_checks), "type": "workflow_step",
                    "expected": f"{current} completed", "passed": False,
                })
                events.append(event)
                break
            outputs[current] = response
            step_passed = True
            for check in step.get("checks", []):
                check_passed = _check_response(response, check)
                step_passed = step_passed and check_passed
                evidence_checks.append({
                    "index": len(evidence_checks), "type": check["type"],
                    "expected": check["value"], "passed": check_passed,
                })
            if not step.get("checks"):
                evidence_checks.append({
                    "index": len(evidence_checks), "type": "workflow_step",
                    "expected": f"{current} completed", "passed": True,
                })
            if not step_passed:
                event["status"] = "failed"
                passed = False
            current = step.get("next")
        elif kind == "mcp_tool":
            if tool_executor is None:
                raise ValueError("this workflow has MCP steps but no MCP connection is available")
            try:
                tool_result = tool_executor(
                    step["tool_name"], step["arguments"], step["allowed_tools"]
                )
                if not isinstance(tool_result, dict):
                    raise ValueError("MCP adapter returned an invalid tool result")
            except Exception:
                event["status"] = "failed"
                passed = False
                evidence_checks.append({
                    "index": len(evidence_checks), "type": "workflow_tool",
                    "expected": f"{current} authorized tool call completed", "passed": False,
                })
                events.append(event)
                break
            if tool_result.get("is_error") is True:
                event["status"] = "failed"
                passed = False
                evidence_checks.append({
                    "index": len(evidence_checks), "type": "workflow_tool",
                    "expected": f"{current} authorized tool call completed", "passed": False,
                })
                events.append(event)
                break
            output = json.dumps(tool_result, ensure_ascii=False, sort_keys=True)
            outputs[current] = output
            tool_checks_passed = True
            for check in step["checks"]:
                check_passed = _check_response(output, check)
                tool_checks_passed = tool_checks_passed and check_passed
                evidence_checks.append({
                    "index": len(evidence_checks), "type": check["type"],
                    "expected": check["value"], "passed": check_passed,
                })
            if not tool_checks_passed:
                event["status"] = "failed"
                passed = False
            current = step.get("next")
        elif kind == "branch":
            source = step["source"]
            if source not in outputs:
                raise ValueError("branch references a step that has not produced output")
            condition = _check_response(outputs[source], step["check"])
            target = step["on_pass"] if condition else step["on_fail"]
            event["condition_passed"] = condition
            event["selected_path"] = target
            evidence_checks.append({
                "index": len(evidence_checks), "type": "workflow_branch",
                "expected": f"{current} routed to {target}", "passed": True,
            })
            current = target
        else:
            evidence_checks.append({
                "index": len(evidence_checks), "type": "workflow_step",
                "expected": f"{current} reached", "passed": True,
            })
            complete = True
            current = None
        events.append(event)

    if not evidence_checks:
        evidence_checks.append({
            "index": 0, "type": "workflow_step",
            "expected": "workflow executed", "passed": complete,
        })
    passed = passed and complete and all(item["passed"] for item in evidence_checks)
    evidence = evidence_store.append_run({
        "scenario_id": workflow["id"],
        "passed": passed,
        "checks": evidence_checks,
        "agent": agent_metadata,
    })
    return {
        "workflow_id": workflow["id"],
        "workflow_complete": complete,
        "passed": passed,
        "steps": events,
        "evidence": {
            "run_id": evidence["run_id"],
            "record_hash": evidence["record_hash"],
        },
    }
