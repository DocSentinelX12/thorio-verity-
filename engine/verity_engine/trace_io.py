"""Privacy-conscious importer for OpenTelemetry OTLP JSON trace exports."""

import json
import re
from pathlib import Path
from typing import Any

_MAX_TRACE_BYTES = 5 * 1024 * 1024
_MAX_SPANS = 20_000
_HEX_TRACE_ID = re.compile(r"^[0-9a-fA-F]{32}$")
_HEX_SPAN_ID = re.compile(r"^[0-9a-fA-F]{16}$")
_DECIMAL_NANOSECONDS = re.compile(r"^[0-9]+$")
_SAFE_TOOL_METADATA_KEYS = {
    "gen_ai.tool.name",
    "mcp.tool.name",
    "tool.name",
    "gen_ai.operation.name",
    "mcp.method",
}
_SAFE_TOOL_VALUE = re.compile(r"^[A-Za-z0-9_.:/-]{1,128}$")


def _timestamp(value: Any, field: str) -> int:
    if not isinstance(value, str) or not _DECIMAL_NANOSECONDS.fullmatch(value):
        raise ValueError(f"{field} must be a decimal string of nanoseconds")
    return int(value)


def _service_name(resource: Any) -> str | None:
    if resource is None:
        return None
    if not isinstance(resource, dict):
        raise ValueError("resource must be an object")
    attributes = resource.get("attributes", [])
    if not isinstance(attributes, list):
        raise ValueError("resource.attributes must be a list")
    names = []
    for attribute in attributes:
        if not isinstance(attribute, dict):
            raise ValueError("resource attribute must be an object")
        if attribute.get("key") == "service.name":
            value = attribute.get("value")
            if not isinstance(value, dict) or not isinstance(value.get("stringValue"), str):
                raise ValueError("service.name must use an OTLP stringValue")
            names.append(value["stringValue"])
    if len(names) > 1:
        raise ValueError("resource contains duplicate service.name attributes")
    return names[0] if names else None


def _safe_tool_metadata(span: dict[str, Any]) -> dict[str, str]:
    attributes = span.get("attributes", [])
    if not isinstance(attributes, list):
        raise ValueError("span.attributes must be a list when tool metadata is enabled")
    found: dict[str, str] = {}
    for attribute in attributes:
        if not isinstance(attribute, dict):
            raise ValueError("span attribute must be an object")
        key = attribute.get("key")
        if not isinstance(key, str):
            raise ValueError("span attribute key must be a string")
        if key not in _SAFE_TOOL_METADATA_KEYS:
            continue
        if key in found:
            raise ValueError(f"span contains duplicate {key} metadata")
        value = attribute.get("value")
        if (
            not isinstance(value, dict)
            or not isinstance(value.get("stringValue"), str)
            or not _SAFE_TOOL_VALUE.fullmatch(value["stringValue"])
        ):
            raise ValueError(f"{key} must contain a bounded safe stringValue")
        found[key] = value["stringValue"]

    tool_names = [
        found[key]
        for key in ("gen_ai.tool.name", "mcp.tool.name", "tool.name")
        if key in found
    ]
    operation_names = [
        found[key]
        for key in ("gen_ai.operation.name", "mcp.method")
        if key in found
    ]
    if len(set(tool_names)) > 1:
        raise ValueError("span contains conflicting tool-name metadata")
    if len(set(operation_names)) > 1:
        raise ValueError("span contains conflicting operation-name metadata")
    safe: dict[str, str] = {}
    if tool_names:
        safe["tool_name"] = tool_names[0]
    if operation_names:
        safe["operation_name"] = operation_names[0]
    return safe


def load_otlp_json(
    path: str | Path,
    *,
    include_tool_metadata: bool = False,
) -> dict[str, Any]:
    """Import OTLP JSON metadata; optionally retain only allowlisted tool-name attributes.

    Only service.name is retained from resource attributes. By default, span
    attributes, events, links, status messages, scope metadata, and payload-like
    values are omitted. The opt-in mode retains only bounded tool and operation
    names from a small fixed attribute allowlist; it never retains arguments or
    arbitrary attribute values.
    """
    if type(include_tool_metadata) is not bool:
        raise ValueError("include_tool_metadata must be a boolean")
    trace_path = Path(path)
    if trace_path.stat().st_size > _MAX_TRACE_BYTES:
        raise ValueError("trace file exceeds the 5 MiB size limit")
    raw = trace_path.read_bytes()
    if len(raw) > _MAX_TRACE_BYTES:
        raise ValueError("trace file exceeds the 5 MiB size limit")
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("trace file must contain valid UTF-8 OTLP JSON") from exc
    if not isinstance(document, dict) or set(document) - {"resourceSpans"}:
        raise ValueError("trace root must be an OTLP JSON object containing resourceSpans only")
    resource_spans = document.get("resourceSpans")
    if not isinstance(resource_spans, list):
        raise ValueError("resourceSpans must be a list")

    normalized_spans = []
    seen_ids = set()
    for resource_index, resource_span in enumerate(resource_spans):
        if not isinstance(resource_span, dict):
            raise ValueError(f"resourceSpans[{resource_index}] must be an object")
        if set(resource_span) - {"resource", "scopeSpans", "schemaUrl"}:
            raise ValueError(f"resourceSpans[{resource_index}] has unsupported fields")
        service_name = _service_name(resource_span.get("resource"))
        scope_spans = resource_span.get("scopeSpans")
        if not isinstance(scope_spans, list):
            raise ValueError(f"resourceSpans[{resource_index}].scopeSpans must be a list")
        for scope_index, scope_span in enumerate(scope_spans):
            if not isinstance(scope_span, dict) or not isinstance(scope_span.get("spans"), list):
                raise ValueError(f"scopeSpans[{scope_index}] must contain a spans list")
            if set(scope_span) - {"spans", "scope", "schemaUrl"}:
                raise ValueError(f"scopeSpans[{scope_index}] has unsupported fields")
            for span_index, span in enumerate(scope_span["spans"]):
                if len(normalized_spans) >= _MAX_SPANS:
                    raise ValueError("trace contains more than 20,000 spans")
                if not isinstance(span, dict):
                    raise ValueError("span must be an object")
                required = {"traceId", "spanId", "name", "startTimeUnixNano", "endTimeUnixNano"}
                if not required.issubset(span):
                    raise ValueError(f"span {resource_index}:{scope_index}:{span_index} is missing required fields")
                if set(span) - {
                    "traceId", "spanId", "parentSpanId", "name", "kind", "startTimeUnixNano",
                    "endTimeUnixNano", "status", "events", "links", "attributes", "droppedAttributesCount",
                    "droppedEventsCount", "droppedLinksCount", "flags", "traceState", "schemaUrl"
                }:
                    raise ValueError("span contains unsupported OTLP fields")
                trace_id, span_id = span["traceId"], span["spanId"]
                parent_id = span.get("parentSpanId", "")
                if not isinstance(trace_id, str) or not _HEX_TRACE_ID.fullmatch(trace_id) or int(trace_id, 16) == 0:
                    raise ValueError("traceId must be a non-zero 32-character hexadecimal string")
                if not isinstance(span_id, str) or not _HEX_SPAN_ID.fullmatch(span_id) or int(span_id, 16) == 0:
                    raise ValueError("spanId must be a non-zero 16-character hexadecimal string")
                if not isinstance(parent_id, str) or (parent_id and (
                    not _HEX_SPAN_ID.fullmatch(parent_id)
                    or int(parent_id, 16) == 0
                )):
                    raise ValueError("parentSpanId must be empty or a non-zero 16-character hexadecimal string")
                identity = (trace_id.lower(), span_id.lower())
                if identity in seen_ids:
                    raise ValueError("trace contains a duplicate traceId/spanId pair")
                seen_ids.add(identity)
                name = span["name"]
                if not isinstance(name, str) or not name.strip():
                    raise ValueError("span name must be a non-empty string")
                start = _timestamp(span["startTimeUnixNano"], "startTimeUnixNano")
                end = _timestamp(span["endTimeUnixNano"], "endTimeUnixNano")
                if end < start:
                    raise ValueError("span endTimeUnixNano cannot precede startTimeUnixNano")
                status = span.get("status", {})
                if not isinstance(status, dict):
                    raise ValueError("span status must be an object")
                status_code = status.get("code", 0)
                if type(status_code) is not int or status_code not in (0, 1, 2):
                    raise ValueError("span status.code must be 0 (UNSET), 1 (OK), or 2 (ERROR)")
                events, links = span.get("events", []), span.get("links", [])
                if not isinstance(events, list) or not isinstance(links, list):
                    raise ValueError("span events and links must be lists")
                normalized_span = {
                    "trace_id": trace_id.lower(),
                    "span_id": span_id.lower(),
                    "parent_span_id": parent_id.lower() if parent_id else None,
                    "name": name,
                    "service_name": service_name,
                    "start_time_unix_nano": start,
                    "end_time_unix_nano": end,
                    "duration_ns": end - start,
                    "status_code": status_code,
                    "events_count": len(events),
                    "links_count": len(links),
                }
                if include_tool_metadata:
                    normalized_span.update(_safe_tool_metadata(span))
                normalized_spans.append(normalized_span)
    return {
        "format": "otlp-json",
        "format_version": 1,
        "span_count": len(normalized_spans),
        "spans": normalized_spans,
    }
