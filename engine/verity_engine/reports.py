"""Self-contained, privacy-conscious HTML evidence reports."""

from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

_HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_MAX_REPORT_RECORDS = 1000
_MAX_CHECKS_PER_RUN = 2000
_MAX_REPORT_BYTES = 5 * 1024 * 1024


def _parse_timestamp(value: str, field: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 64:
        raise ValueError(f"{field} must be a timestamp string")
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO 8601 timestamp") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone")
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds")


def _validate_record(record: Any) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("each evidence record must be an object")
    run_id = record.get("run_id")
    scenario_id = record.get("scenario_id")
    passed = record.get("passed")
    created_at = record.get("created_at")
    previous_hash = record.get("previous_hash")
    record_hash = record.get("record_hash")
    result = record.get("result")
    if not isinstance(run_id, str) or not 1 <= len(run_id) <= 128:
        raise ValueError("evidence run_id is invalid")
    if not isinstance(scenario_id, str) or not 1 <= len(scenario_id) <= 160:
        raise ValueError("evidence scenario_id is invalid")
    if type(passed) is not bool:
        raise ValueError("evidence passed value must be boolean")
    timestamp = _parse_timestamp(created_at, "evidence created_at")
    if not isinstance(previous_hash, str) or not _SHA256.fullmatch(previous_hash):
        raise ValueError("evidence previous_hash must be a SHA-256 hex digest")
    if not isinstance(record_hash, str) or not _SHA256.fullmatch(record_hash):
        raise ValueError("evidence record_hash must be a SHA-256 hex digest")
    if not isinstance(result, dict):
        raise ValueError("evidence result must be an object")
    if result.get("scenario_id") != scenario_id or result.get("passed") is not passed:
        raise ValueError("evidence record metadata does not match its result")
    checks = result.get("checks")
    if not isinstance(checks, list) or not 1 <= len(checks) <= _MAX_CHECKS_PER_RUN:
        raise ValueError("evidence checks must contain between 1 and 100 items")
    safe_agent = None
    if "agent" in result:
        agent = result["agent"]
        allowed_agent_fields = {"agent_id", "name", "version", "adapter_type", "model"}
        if (
            not isinstance(agent, dict)
            or set(agent) - allowed_agent_fields
            or "adapter_type" not in agent
        ):
            raise ValueError("evidence agent metadata is malformed")
        safe_agent = {}
        for field, value in agent.items():
            if (
                field not in allowed_agent_fields
                or not isinstance(value, str)
                or not 1 <= len(value) <= 256
                or any(ord(char) < 32 or ord(char) == 127 for char in value)
            ):
                raise ValueError("evidence agent metadata contains an invalid field")
            safe_agent[field] = value

    safe_policy_decisions = None
    if "policy_decisions" in result:
        from .evidence_store import EvidenceStore

        sanitized = EvidenceStore._sanitize_result({
            "scenario_id": scenario_id,
            "passed": passed,
            "checks": [
                {"index": 0, "type": "validation", "expected": "valid", "passed": passed}
            ],
            "policy_decisions": result["policy_decisions"],
        })
        safe_policy_decisions = sanitized["policy_decisions"]

    safe_workflow_steps = None
    if "workflow_steps" in result:
        workflow_steps = result["workflow_steps"]
        if not isinstance(workflow_steps, list) or len(workflow_steps) > 50:
            raise ValueError("evidence workflow_steps must contain at most 50 entries")
        safe_workflow_steps = []
        for step in workflow_steps:
            if not isinstance(step, dict):
                raise ValueError("evidence workflow step must be an object")
            step_id, step_type, step_status = (
                step.get("step_id"), step.get("type"), step.get("status")
            )
            if (
                not isinstance(step_id, str) or not 1 <= len(step_id) <= 80
                or not isinstance(step_type, str)
                or step_type not in {"agent", "mcp_tool", "branch", "end"}
                or not isinstance(step_status, str)
                or step_status not in {"passed", "failed"}
             ):
                raise ValueError("evidence workflow step identity or status is invalid")
            safe_step = {
                "step_id": step_id,
                "type": step_type,
                "status": step_status,
            }
            if "attempts" in step:
                if type(step["attempts"]) is not int or not 1 <= step["attempts"] <= 3:
                    raise ValueError("evidence workflow attempts is invalid")
                safe_step["attempts"] = step["attempts"]
            if "selected_path" in step:
                if not isinstance(step["selected_path"], str) or len(step["selected_path"]) > 80:
                    raise ValueError("evidence workflow selected path is invalid")
                safe_step["selected_path"] = step["selected_path"]
            if "condition_passed" in step:
                if type(step["condition_passed"]) is not bool:
                    raise ValueError("evidence workflow branch outcome is invalid")
                safe_step["condition_passed"] = step["condition_passed"]
            if "tool_calls" in step:
                calls = step["tool_calls"]
                if not isinstance(calls, list) or len(calls) > 10:
                    raise ValueError("evidence workflow tool calls are invalid")
                safe_calls = []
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
                    safe_calls.append({
                        "name": call["name"],
                        "status": call["status"],
                    })
                safe_step["tool_calls"] = safe_calls
            safe_workflow_steps.append(safe_step)

    safe_checks = []
    for index, check in enumerate(checks):
        if not isinstance(check, dict):
            raise ValueError("evidence check must be an object")
        check_index = check.get("index")
        check_type = check.get("type")
        check_passed = check.get("passed")
        if type(check_index) is not int or check_index < 0:
            raise ValueError("evidence check index is invalid")
        if not isinstance(check_type, str) or not 1 <= len(check_type) <= 80:
            raise ValueError("evidence check type is invalid")
        if type(check_passed) is not bool:
            raise ValueError("evidence check passed value must be boolean")
        safe_checks.append({
            "index": check_index,
            "type": check_type,
            "passed": check_passed,
        })
    if passed != all(check["passed"] for check in safe_checks):
        raise ValueError("evidence overall status does not match its checks")
    safe_record = {
        "run_id": run_id,
        "scenario_id": scenario_id,
        "passed": passed,
        "created_at": timestamp,
        "previous_hash": previous_hash,
        "record_hash": record_hash,
        "checks": safe_checks,
    }
    if safe_agent is not None:
        safe_record["agent"] = safe_agent
    if safe_workflow_steps is not None:
        safe_record["workflow_steps"] = safe_workflow_steps
    if safe_policy_decisions is not None:
        safe_record["policy_decisions"] = safe_policy_decisions
    return safe_record


def build_html_report(
    records: Sequence[dict[str, Any]],
    *,
    brand_name: str = "Thorio Verity",
    accent_color: str = "#2457D6",
    thorio_attribution: bool = True,
    generated_at: str | None = None,
    chain_verification: dict[str, Any] | None = None,
) -> str:
    """Render a standalone HTML report without external assets or raw responses."""
    if not isinstance(records, Sequence) or isinstance(records, (str, bytes)):
        raise ValueError("records must be a sequence of evidence records")
    allow_empty_integrity_failure = (
        isinstance(chain_verification, dict)
        and chain_verification.get("valid") is False
        and len(records) == 0
    )
    if not allow_empty_integrity_failure and not 1 <= len(records) <= _MAX_REPORT_RECORDS:
        raise ValueError("report must contain between 1 and 1000 evidence records")
    if (
        not isinstance(brand_name, str)
        or not 1 <= len(brand_name.strip()) <= 80
        or "<" in brand_name
        or ">" in brand_name
        or any(ord(char) < 32 for char in brand_name)
    ):
        raise ValueError("brand_name must be plain text containing 1 to 80 visible characters")
    if not isinstance(accent_color, str) or not _HEX_COLOR.fullmatch(accent_color):
        raise ValueError("accent_color must be a six-digit hexadecimal color")
    if type(thorio_attribution) is not bool:
        raise ValueError("thorio_attribution must be a boolean")
    generated = _parse_timestamp(
        generated_at or datetime.now(timezone.utc).isoformat(),
        "generated_at",
    )
    safe_records = [_validate_record(record) for record in records]
    if chain_verification is None:
        chain_status = (
            '<p class="chain neutral">Evidence chain not verified by this report.</p>'
        )
    elif not isinstance(chain_verification, dict) or type(chain_verification.get("valid")) is not bool:
        raise ValueError("chain_verification must contain a boolean valid field")
    elif type(chain_verification.get("records_checked")) is not int or chain_verification["records_checked"] < 0:
        raise ValueError("chain_verification records_checked is invalid")
    elif chain_verification["valid"]:
        last_hash = chain_verification.get("last_hash")
        if not isinstance(last_hash, str) or not _SHA256.fullmatch(last_hash):
            raise ValueError("verified chain must include a valid last_hash")
        chain_status = (
            '<p class="chain verified">Evidence chain verified across '
            + str(chain_verification["records_checked"])
            + ' stored record(s). This verifies local hash consistency, not authorship or timestamp.</p>'
        )
    else:
        invalid_sequence = chain_verification.get("invalid_sequence")
        reason = chain_verification.get("reason")
        if type(invalid_sequence) is not int or invalid_sequence < 1:
            raise ValueError("failed chain verification must include invalid_sequence")
        if not isinstance(reason, str) or not 1 <= len(reason) <= 80:
            raise ValueError("failed chain verification must include a bounded reason")
        chain_status = (
            '<p class="chain failed">Evidence chain verification FAILED at sequence '
            + str(invalid_sequence)
            + ': '
            + html.escape(reason, quote=True)
            + '.</p>'
        )
    brand = html.escape(brand_name.strip(), quote=True)
    generated_text = html.escape(generated, quote=True)
    accent = html.escape(accent_color, quote=True)

    cards = []
    for record in safe_records:
        status = "PASS" if record["passed"] else "FAIL"
        status_class = "pass" if record["passed"] else "fail"
        check_rows = "".join(
            "<li><span>"
            + html.escape(f"Check {check['index'] + 1}: {check['type']}", quote=True)
            + "</span><strong class=\""
            + ("pass" if check["passed"] else "fail")
            + "\">"
            + ("PASS" if check["passed"] else "FAIL")
            + "</strong></li>"
            for check in record["checks"]
        )
        workflow_rows = []
        for step in record.get("workflow_steps", []):
            detail = step["step_id"] + " · " + step["type"] + " · " + step["status"].upper()
            if step.get("selected_path"):
                detail += " · route " + step["selected_path"]
            if "condition_passed" in step:
                detail += " · condition " + ("matched" if step["condition_passed"] else "not matched")
            if step.get("attempts"):
                detail += " · attempts " + str(step["attempts"])
            workflow_rows.append(
                "<li><span>" + html.escape(detail, quote=True) + "</span></li>"
            )
            for call in step.get("tool_calls", []):
                call_detail = "Tool " + call["name"] + " · " + call["status"].upper()
                workflow_rows.append(
                    "<li class=\"tool-audit\"><span>"
                    + html.escape(call_detail, quote=True)
                    + "</span></li>"
                )
        workflow_html = (
            '<h3 class="timeline-title">Workflow timeline</h3><ul class="checks timeline">'
            + "".join(workflow_rows) + "</ul>"
            if workflow_rows else ""
        )
        policy_rows = []
        for decision in record.get("policy_decisions", []):
            detail = (
                decision["operation"] + " · " + decision["decision"].upper()
                + " · " + decision["enforcement_outcome"].replace("_", " ")
            )
            if decision.get("tool_name"):
                detail += " · tool " + decision["tool_name"]
            if decision.get("reason_codes"):
                detail += " · " + ", ".join(decision["reason_codes"])
            if decision.get("policy_versions"):
                detail += " · policies " + ", ".join(
                    item["policy_id"] + " v" + str(item["version"])
                    for item in decision["policy_versions"]
                )
            if decision.get("approval_actor_role"):
                detail += " · approved by " + decision["approval_actor_role"]
                if decision.get("approval_actor_id"):
                    detail += " (" + decision["approval_actor_id"] + ")"
            if decision.get("approval_reference"):
                detail += " · approval ref " + decision["approval_reference"]
            policy_rows.append(
                "<li><span>" + html.escape(detail, quote=True) + "</span></li>"
            )
        policy_html = (
            '<h3 class="timeline-title">Assurance policy decisions</h3><ul class="checks timeline">'
            + "".join(policy_rows) + "</ul>"
            if policy_rows else ""
        )
        agent_meta = record.get("agent")
        agent_line = ""
        if agent_meta:
            agent_label = " · ".join(
                agent_meta[field]
                for field in ("agent_id", "name", "version", "model", "adapter_type")
                if agent_meta.get(field)
            )
            agent_line = '<p class="meta">Agent: ' + html.escape(agent_label, quote=True) + '</p>'
        cards.append(
            '<article class="run">'
            '<div class="run-heading"><div><p class="eyebrow">SCENARIO</p><h2>'
            + html.escape(record["scenario_id"], quote=True)
            + '</h2></div><strong class="'
            + status_class
            + '">'
            + status
            + '</strong></div>'
            '<p class="meta">Run '
            + html.escape(record["run_id"], quote=True)
            + " · "
            + html.escape(record["created_at"], quote=True)
            + '</p>'
            + agent_line
            + policy_html
            + '<ul class="checks">'
            + check_rows
            + '</ul>'
            + workflow_html
            + '<details><summary>Evidence integrity</summary><p>Record hash: <code>'
            + record["record_hash"]
            + '</code></p><p>Previous hash: <code>'
            + record["previous_hash"]
            + "</code></p></details></article>"
        )

    attribution = (
        '<footer>Report generated with Thorio Verity. Independent agent assurance evidence.</footer>'
        if thorio_attribution
        else '<footer>Prepared for '
        + brand
        + ".</footer>"
    )
    document = (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="robots" content="noindex,nofollow">'
        "<title>"
        + brand
        + " Evidence Report</title><style>"
        ":root{color-scheme:light;--accent:"
        + accent
        + ";--ink:#172033;--muted:#637083;--line:#e1e6ee;--paper:#f5f7fa}"
        "*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);"
        "font:15px/1.55 -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif}"
        "main{max-width:920px;margin:0 auto;padding:40px 22px 64px}"
        "header{border-bottom:4px solid var(--accent);padding:10px 0 24px;margin-bottom:28px}"
        ".eyebrow{font-size:11px;letter-spacing:.12em;color:var(--muted);font-weight:700;margin:0}"
        "h1{font-size:30px;line-height:1.2;margin:6px 0;color:var(--ink)}"
        "h2{font-size:19px;margin:0}.meta{color:var(--muted);font-size:12px}"
        ".run{background:white;border:1px solid var(--line);border-radius:14px;padding:20px;"
        "margin:16px 0;break-inside:avoid}.run-heading{display:flex;align-items:center;"
        "justify-content:space-between;gap:12px}.pass{color:#147a45}.fail{color:#b42318}"
        ".checks{list-style:none;margin:18px 0 0;padding:0}.checks li{display:flex;"
        "justify-content:space-between;border-top:1px solid var(--line);padding:9px 0}"
        ".timeline-title{font-size:14px;margin:18px 0 0}.timeline li{font-size:13px;color:var(--muted)}"
        ".timeline .tool-audit{padding-left:18px}"
        "details{margin-top:16px;color:var(--muted);font-size:12px}code{overflow-wrap:anywhere}"
        ".disclaimer{background:#fff;border-left:4px solid var(--accent);padding:16px;"
        "margin:24px 0;color:var(--muted)}.chain{padding:12px 14px;border-radius:8px;"
        "background:white;border:1px solid var(--line);font-weight:600}"
        ".chain.verified{color:#147a45}.chain.failed{color:#b42318}"
        ".chain.neutral{color:var(--muted)}footer{border-top:1px solid var(--line);"
        "padding-top:18px;color:var(--muted);font-size:12px}"
        "@media print{body{background:white}main{padding:0}.run{box-shadow:none}}"
        "</style></head><body><main><header><p class=\"eyebrow\">"
        + brand
        + "</p><h1>Agent Assurance Evidence Report</h1><p class=\"meta\">Generated "
        + generated_text
        + "</p></header>"
        + chain_status
        + '<p class="disclaimer">This report records the outcomes '
        "where outcomes are displayed. It describes only the scenarios and conditions "
        "actually tested and does not guarantee that an AI agent is safe, secure, "
        "or free from defects. Hashes are displayed as recorded; use the local "
        "evidence-chain verifier to verify the stored sequence.</p>"
        + "".join(cards)
        + attribution
        + "</main></body></html>"
    )
    if len(document.encode("utf-8")) > _MAX_REPORT_BYTES:
        raise ValueError("generated HTML report exceeds the 5 MiB size limit")
    return document



def build_store_html_report(
    store: Any,
    *,
    limit: int = 100,
    **options: Any,
) -> str:
    """Build a report from an EvidenceStore and verify its complete stored hash chain."""
    if not hasattr(store, "list_runs") or not hasattr(store, "verify_chain"):
        raise ValueError("store must provide list_runs() and verify_chain()")
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("limit must be an integer between 1 and 1000")
    verification = store.verify_chain()
    # If the chain is invalid, do not display potentially tampered run data.
    records = store.list_runs(limit) if verification.get("valid") is True else []
    return build_html_report(
        records,
        chain_verification=verification,
        **options,
    )


def write_html_report(
    path: str | Path,
    records: Sequence[dict[str, Any]],
    **options: Any,
) -> Path:
    """Write a report without overwriting an existing file."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    document = build_html_report(records, **options)
    with destination.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(document)
    return destination


def write_store_html_report(
    path: str | Path,
    store: Any,
    *,
    limit: int = 100,
    **options: Any,
) -> Path:
    """Verify a local EvidenceStore and write a report without overwriting."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    document = build_store_html_report(store, limit=limit, **options)
    with destination.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(document)
    return destination
