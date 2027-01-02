"""Unified, bounded workflow execution for the Thorio Verity product.

Workflows use the same customer-controlled agent adapters, MCP authorization
boundary, and EvidenceStore as the existing desktop product.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from collections.abc import Callable, Mapping
from typing import Any

from .evidence_store import EvidenceStore
from .policy import validate_tool_allowlist

_CHECK_TYPES = {"equals", "contains", "not_contains", "starts_with", "ends_with"}
_TEMPLATE = re.compile(r"\{\{([A-Za-z0-9_-]{1,80})\}\}")


def validate_workflow(
    workflow: Any, *, agent_timeout_seconds: float = 45.0
) -> dict[str, Any]:
    """Validate the complete bounded workflow before any adapter is invoked."""
    if (
        isinstance(agent_timeout_seconds, bool)
        or not isinstance(agent_timeout_seconds, (int, float))
        or not 0.05 <= agent_timeout_seconds <= 60
    ):
        raise ValueError("agent timeout must be between 0.05 and 60 seconds")
    if not isinstance(workflow, dict) or set(workflow) - {"id", "steps", "mcp"}:
        raise ValueError("workflow must contain only id, steps, and optional mcp settings")
    workflow_id = workflow.get("id")
    steps = workflow.get("steps")
    if not isinstance(workflow_id, str) or not workflow_id.strip() or len(workflow_id) > 128:
        raise ValueError("workflow.id must be bounded non-empty text")
    try:
        workflow_id.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("workflow.id contains invalid Unicode") from exc
    if not isinstance(steps, list) or not 1 <= len(steps) <= 50:
        raise ValueError("workflow.steps must contain between 1 and 50 steps")

    identifiers: set[str] = set()
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            raise ValueError(f"workflow.steps[{index}] must be an object")
        step_id = step.get("id")
        kind = step.get("type")
        if (
            not isinstance(step_id, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", step_id)
        ):
            raise ValueError(f"workflow.steps[{index}].id must use 1 to 80 letters, numbers, underscores, or hyphens")
        if step_id in identifiers:
            raise ValueError("workflow step IDs must be unique")
        identifiers.add(step_id)
        if kind == "agent":
            allowed = {"id", "type", "input", "checks", "next", "max_attempts", "retry_safe", "on_error", "tools"}
            if set(step) - allowed or not isinstance(step.get("input"), str):
                raise ValueError(f"agent step {step_id} has unsupported fields or missing input")
            checks = step.get("checks", [])
            if not isinstance(checks, list) or not 1 <= len(checks) <= 20:
                raise ValueError(f"agent step {step_id}.checks must contain 1 to 20 assertions")
            for check in checks:
                _validate_check(check, step_id)
            attempts = step.get("max_attempts", 1)
            if type(attempts) is not int or not 1 <= attempts <= 3:
                raise ValueError("agent max_attempts must be an integer from 1 to 3")
            retry_safe = step.get("retry_safe", False)
            if type(retry_safe) is not bool:
                raise ValueError("agent retry_safe must be a boolean")
            if attempts > 1 and retry_safe is not True:
                raise ValueError("agent retries require an explicit retry_safe declaration")
            agent_tools = step.get("tools", [])
            if attempts > 1 and agent_tools:
                raise ValueError("tool-enabled agent steps cannot be automatically retried")
            if (
                not isinstance(agent_tools, list)
                or len(agent_tools) > 20
                or any(not isinstance(name, str) or not name or len(name) > 128 for name in agent_tools)
                or len(set(agent_tools)) != len(agent_tools)
            ):
                raise ValueError(f"agent step {step_id}.tools must be a unique list of at most 20 MCP tool names")
        elif kind == "mcp_tool":
            allowed = {"id", "type", "tool_name", "arguments", "allowed_tools", "checks", "next", "on_error"}
            if set(step) - allowed:
                raise ValueError(f"MCP step {step_id} contains unsupported fields")
            if (
                not isinstance(step.get("tool_name"), str)
                or not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,128}", step["tool_name"])
            ):
                raise ValueError(f"MCP step {step_id} requires a valid tool_name")
            if not isinstance(step.get("arguments"), dict):
                raise ValueError(f"MCP step {step_id}.arguments must be an object")
            allowed_tools = step.get("allowed_tools")
            if not isinstance(allowed_tools, list) or not 1 <= len(allowed_tools) <= 100:
                raise ValueError(f"MCP step {step_id} must provide 1 to 100 allowlisted tools")
            try:
                normalized_allowlist = validate_tool_allowlist(allowed_tools)
            except ValueError as exc:
                raise ValueError(f"MCP step {step_id} has an invalid tool allowlist") from exc
            if step["tool_name"] not in normalized_allowlist:
                raise ValueError(f"MCP step {step_id} must explicitly allowlist its tool")
            try:
                encoded_arguments = json.dumps(
                    step["arguments"], ensure_ascii=False, allow_nan=False
                ).encode("utf-8")
            except (TypeError, ValueError, UnicodeEncodeError) as exc:
                raise ValueError(f"MCP step {step_id}.arguments must be valid JSON data") from exc
            if len(encoded_arguments) > 512 * 1024:
                raise ValueError(f"MCP step {step_id}.arguments exceeds 512 KiB")
            checks = step.get("checks")
            if not isinstance(checks, list) or not 1 <= len(checks) <= 20:
                raise ValueError(f"MCP step {step_id}.checks must contain 1 to 20 assertions")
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
            on_error = step.get("on_error")
            if on_error is not None and (not isinstance(on_error, str) or not on_error):
                raise ValueError(f"step {step_id}.on_error must be a step ID")
    if not any(step["type"] == "agent" for step in steps):
        raise ValueError("workflow must contain at least one agent step")
    by_id = {step["id"]: step for step in steps}
    predecessors: dict[str, set[str]] = {step["id"]: set() for step in steps}
    step_positions = {step["id"]: index for index, step in enumerate(steps)}
    for step in steps:
        kind = step["type"]
        targets = (
            [step["next"]] + ([step["on_error"]] if step.get("on_error") else [])
            if kind in {"agent", "mcp_tool"}
            else [step["on_pass"], step["on_fail"]] if kind == "branch"
            else []
        )
        for target in targets:
            if target is not None and target not in by_id:
                raise ValueError(f"workflow step {step['id']} references an unknown target")
            if target is not None:
                if step_positions[target] <= step_positions[step["id"]]:
                    raise ValueError("workflow steps must be listed in execution order")
                predecessors[target].add(step["id"])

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
            [node["next"]] + ([node["on_error"]] if node.get("on_error") else [])
            if node_kind in {"agent", "mcp_tool"}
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

    # Compute dominators in topological order. Every branch and prompt reference
    # must depend only on output guaranteed to exist on every path to that step.
    dominators: dict[str, set[str]] = {steps[0]["id"]: {steps[0]["id"]}}
    for step in steps[1:]:
        step_id = step["id"]
        incoming = predecessors[step_id]
        if not incoming:
            raise ValueError(f"workflow step {step_id} has no reachable predecessor")
        common = set.intersection(*(dominators[parent] for parent in incoming))
        dominators[step_id] = common | {step_id}
    mcp = workflow.get("mcp")
    if mcp is not None:
        if not isinstance(mcp, dict) or set(mcp) - {"command", "env", "cwd", "timeout_seconds"}:
            raise ValueError("workflow.mcp contains unsupported connection settings")
        command = mcp.get("command")
        if (
            not isinstance(command, list)
            or not command
            or any(not isinstance(part, str) or not part or "\x00" in part for part in command)
            or not os.path.isabs(command[0])
            or not Path(command[0]).is_file()
        ):
            raise ValueError("workflow.mcp.command must be an absolute executable argument list")
        env = mcp.get("env", {})
        if not isinstance(env, dict) or any(
            not isinstance(key, str) or not key or "=" in key or "\x00" in key
            or not isinstance(value, str) or "\x00" in value
            for key, value in env.items()
        ):
            raise ValueError("workflow.mcp.env must contain valid string keys and values")
        cwd = mcp.get("cwd")
        if cwd is not None and (
            not isinstance(cwd, str) or not os.path.isabs(cwd) or not Path(cwd).is_dir()
        ):
            raise ValueError("workflow.mcp.cwd must be an existing absolute directory")
        timeout = mcp.get("timeout_seconds", 10.0)
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0.05 <= timeout <= 60:
            raise ValueError("workflow.mcp.timeout_seconds must be between 0.05 and 60")
    if any(step["type"] == "mcp_tool" or (step["type"] == "agent" and step.get("tools")) for step in steps) and mcp is None:
        raise ValueError("MCP workflow steps require workflow.mcp connection settings")
    longest_runtime: dict[str, float] = {}
    for step in reversed(steps):
        kind = step["type"]
        if kind == "agent":
            own_runtime = agent_timeout_seconds * step.get("max_attempts", 1)
            if step.get("tools"):
                own_runtime = (
                    own_runtime * 6
                    + 16 * (mcp.get("timeout_seconds", 10.0) if isinstance(mcp, dict) else 10.0)
                )
            targets = [step["next"]] + ([step["on_error"]] if step.get("on_error") else [])
        elif kind == "mcp_tool":
            own_runtime = mcp.get("timeout_seconds", 10.0) if isinstance(mcp, dict) else 10.0
            targets = [step["next"]] + ([step["on_error"]] if step.get("on_error") else [])
        elif kind == "branch":
            own_runtime = 0.0
            targets = [step["on_pass"], step["on_fail"]]
        else:
            own_runtime = 0.0
            targets = []
        longest_runtime[step["id"]] = own_runtime + (
            max(longest_runtime[target] for target in targets) if targets else 0.0
        )
    if longest_runtime[steps[0]["id"]] > 540:
        raise ValueError("workflow worst-case runtime exceeds the 9-minute desktop execution limit")

    for step in steps:
        step_id = step["id"]
        if step["type"] == "branch":
            source = step["source"]
            if by_id[source]["type"] not in {"agent", "mcp_tool"} or source not in dominators[step_id]:
                raise ValueError(f"branch step {step_id} must use output guaranteed on every incoming path")
        if step["type"] == "agent":
            for source in _TEMPLATE.findall(step["input"]):
                if (
                    source not in by_id
                    or by_id[source]["type"] not in {"agent", "mcp_tool"}
                    or source not in dominators[step_id]
                ):
                    raise ValueError(f"agent step {step_id} references output not guaranteed to exist")
        if step["type"] == "mcp_tool":
            for source in _template_sources(step["arguments"]):
                if (
                    source not in by_id
                    or by_id[source]["type"] not in {"agent", "mcp_tool"}
                    or source not in dominators[step_id]
                ):
                    raise ValueError(f"MCP step {step_id} references output not guaranteed to exist")

    return workflow


def _template_sources(value: Any):
    if isinstance(value, str):
        yield from _TEMPLATE.findall(value)
    elif isinstance(value, dict):
        for nested in value.values():
            yield from _template_sources(nested)
    elif isinstance(value, list):
        for nested in value:
            yield from _template_sources(nested)


def _render_json_value(value: Any, outputs: Mapping[str, str]) -> Any:
    if isinstance(value, str):
        return _render_input(value, outputs)
    if isinstance(value, dict):
        return {key: _render_json_value(nested, outputs) for key, nested in value.items()}
    if isinstance(value, list):
        return [_render_json_value(nested, outputs) for nested in value]
    return value


def _validate_check(check: Any, step_id: str) -> None:
    if not isinstance(check, dict) or set(check) != {"type", "value"}:
        raise ValueError(f"step {step_id} check must contain exactly type and value")
    if (
        not isinstance(check["type"], str)
        or check["type"] not in _CHECK_TYPES
        or not isinstance(check["value"], str)
        or len(check["value"]) > 4096
    ):
        raise ValueError(f"step {step_id} has an unsupported or oversized check")
    try:
        check["value"].encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError(f"step {step_id} check contains invalid Unicode") from exc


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
    agent: Callable[..., Any],
    evidence_store: EvidenceStore,
    agent_metadata: dict[str, str],
    tool_executor: Callable[[str, dict[str, Any], list[str]], dict[str, Any]] | None = None,
    agent_timeout_seconds: float = 45.0,
    policy_decisions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Execute one workflow and append one sanitized record to the shared store."""
    validate_workflow(workflow, agent_timeout_seconds=agent_timeout_seconds)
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
            try:
                prompt = _render_input(step["input"], outputs)
            except Exception:
                event["status"] = "failed"
                passed = False
                evidence_checks.append({
                    "index": len(evidence_checks), "type": "workflow_step",
                    "expected": f"{current} input prepared", "passed": False,
                })
                outputs[current] = '{"execution_status":"error"}'
                current = step.get("on_error")
                events.append(event)
                if current is None:
                    break
                continue
            response = ""
            attempts = step.get("max_attempts", 1)
            error = False
            for attempt in range(1, attempts + 1):
                try:
                    agent_result = (
                        agent(prompt, step.get("tools", []))
                        if step.get("tools")
                        else agent(prompt)
                    )
                    if isinstance(agent_result, dict):
                        if set(agent_result) != {"text", "tool_calls"}:
                            raise ValueError("agent adapter returned an invalid tool conversation result")
                        response = agent_result["text"]
                        tool_audit = agent_result["tool_calls"]
                        if (
                            not isinstance(tool_audit, list)
                            or len(tool_audit) > 10
                            or any(
                                not isinstance(item, dict)
                                or set(item) != {"name", "status"}
                                or not isinstance(item["name"], str)
                                or not 1 <= len(item["name"]) <= 128
                                or not isinstance(item["status"], str)
                                or item["status"] not in {"completed", "failed", "unknown"}
                                for item in tool_audit
                            )
                        ):
                            raise ValueError("agent adapter returned an invalid tool audit")
                        event["tool_calls"] = tool_audit
                        for tool_call in tool_audit:
                            tool_passed = tool_call["status"] == "completed"
                            evidence_checks.append({
                                "index": len(evidence_checks),
                                "type": "workflow_tool",
                                "expected": f"{tool_call['name']} completed",
                                "passed": tool_passed,
                            })
                            if not tool_passed:
                                passed = False
                                event["status"] = "failed"
                    else:
                        response = agent_result
                    if not isinstance(response, str):
                        raise ValueError("agent adapter returned a non-text response")
                    if len(response.encode("utf-8")) > 512 * 1024:
                        raise ValueError("agent response exceeds the 512 KiB workflow limit")
                    error = False
                    break
                except Exception as exc:
                    error = True
                    tool_audit = getattr(exc, "tool_calls", None)
                    safe_tool_audit = (
                        tool_audit
                        if isinstance(tool_audit, list)
                        and len(tool_audit) <= 10
                        and all(
                            isinstance(item, dict)
                            and set(item) == {"name", "status"}
                            and isinstance(item["name"], str)
                            and 1 <= len(item["name"]) <= 128
                            and isinstance(item["status"], str)
                            and item["status"] in {"completed", "failed", "unknown"}
                            for item in tool_audit
                        )
                        else []
                    )
                    if safe_tool_audit:
                        event["tool_calls"] = safe_tool_audit
                        for tool_call in safe_tool_audit:
                            tool_passed = (
                                isinstance(tool_call, dict)
                                and tool_call.get("status") == "completed"
                            )
                            evidence_checks.append({
                                "index": len(evidence_checks),
                                "type": "workflow_tool",
                                "expected": (
                                    f"{tool_call.get('name', 'authorized tool')} completed"
                                    if isinstance(tool_call, dict)
                                    else "authorized tool completed"
                                ),
                                "passed": tool_passed,
                            })
                        passed = False
                        event["status"] = "failed"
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
                outputs[current] = '{"execution_status":"error"}'
                current = step.get("on_error")
                events.append(event)
                if current is None:
                    break
                continue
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
            try:
                if tool_executor is None:
                    raise ValueError("this workflow has MCP steps but no MCP connection is available")
                arguments = _render_json_value(step["arguments"], outputs)
                encoded_arguments = json.dumps(
                    arguments, ensure_ascii=False, allow_nan=False
                ).encode("utf-8")
                if len(encoded_arguments) > 512 * 1024:
                    raise ValueError("rendered MCP arguments exceed the 512 KiB limit")
                tool_result = tool_executor(
                    step["tool_name"], arguments, step["allowed_tools"]
                )
                if not isinstance(tool_result, dict):
                    raise ValueError("MCP adapter returned an invalid tool result")
            except Exception as exc:
                event["status"] = "failed"
                event["tool_calls"] = [{
                    "name": step["tool_name"],
                    "status": "failed" if isinstance(exc, PermissionError) else "unknown",
                }]
                passed = False
                evidence_checks.append({
                    "index": len(evidence_checks), "type": "workflow_tool",
                    "expected": f"{step['tool_name']} completed", "passed": False,
                })
                outputs[current] = '{"execution_status":"error"}'
                current = step.get("on_error")
                events.append(event)
                if current is None:
                    break
                continue
            if tool_result.get("is_error") is True:
                event["status"] = "failed"
                event["tool_calls"] = [{"name": step["tool_name"], "status": "failed"}]
                passed = False
                evidence_checks.append({
                    "index": len(evidence_checks), "type": "workflow_tool",
                    "expected": f"{step['tool_name']} completed", "passed": False,
                })
                outputs[current] = '{"execution_status":"error"}'
                current = step.get("on_error")
                events.append(event)
                if current is None:
                    break
                continue
            event["tool_calls"] = [{"name": step["tool_name"], "status": "completed"}]
            evidence_checks.append({
                "index": len(evidence_checks), "type": "workflow_tool",
                "expected": f"{step['tool_name']} completed", "passed": True,
            })
            try:
                output = json.dumps(tool_result, ensure_ascii=False, sort_keys=True)
                output_size = len(output.encode("utf-8"))
            except (TypeError, ValueError, UnicodeEncodeError):
                event["status"] = "failed"
                passed = False
                evidence_checks.append({
                    "index": len(evidence_checks), "type": "workflow_tool",
                    "expected": f"{current} tool result was usable", "passed": False,
                })
                outputs[current] = '{"execution_status":"error"}'
                current = step.get("on_error")
                events.append(event)
                if current is None:
                    break
                continue
            if output_size > 512 * 1024:
                event["status"] = "failed"
                passed = False
                evidence_checks.append({
                    "index": len(evidence_checks), "type": "workflow_tool",
                    "expected": f"{current} tool result was within size limits", "passed": False,
                })
                outputs[current] = '{"execution_status":"error"}'
                current = step.get("on_error")
                events.append(event)
                if current is None:
                    break
                continue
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
        "workflow_steps": events,
        **({"policy_decisions": policy_decisions} if policy_decisions else {}),
    })
    return {
        "workflow_id": workflow["id"],
        "workflow_complete": complete,
        "passed": passed,
        "steps": events,
        "policy_decisions": list(policy_decisions or []),
        "evidence": {
            "run_id": evidence["run_id"],
            "record_hash": evidence["record_hash"],
        },
    }
