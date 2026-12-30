# OpenTelemetry Trace Import (Initial)

Thorio Verity includes an initial offline importer for OpenTelemetry Protocol (OTLP) JSON trace exports. It accepts a JSON document with a top-level `resourceSpans` array and normalizes span metadata for later history and regression features.

## Supported input

- OTLP JSON trace export documents with `resourceSpans`, `scopeSpans`, and `spans`.
- Trace IDs and span IDs represented as non-zero hexadecimal strings of the expected lengths.
- Nanosecond timestamps represented as decimal strings.
- Optional resource `service.name` string attribute.
- Optional span status, events, links, parent span ID, and standard OTLP span metadata fields.

The importer is intentionally limited to OTLP JSON files. It does not currently connect to an OTLP collector, receive OTLP/gRPC, read arbitrary vendor-specific formats, or import metric/log signals.

## Privacy behavior

The importer does not retain span attributes, resource attributes other than `service.name`, event contents, link contents, status messages, scope metadata, prompts, or tool payloads. It only retains normalized identifiers, span name, service name, start/end timestamps, duration, status code, and event/link counts.

Trace IDs, span names, service names, and timing metadata can still be sensitive operational information. Review imported results and follow your organization's retention policy. The source file is read locally and is not transmitted by this importer.

## Limits and validation

- Maximum input file size: 5 MiB.
- Maximum number of spans: 20,000.
- Invalid UTF-8 or JSON is rejected.
- Invalid identifiers, timestamps, status codes, duplicate trace/span IDs, and end-before-start spans are rejected.
- Unknown fields outside the supported OTLP JSON structure are rejected rather than silently interpreted.

## API

```python
from verity_engine import load_otlp_json

trace = load_otlp_json("trace-export.json")
print(trace["span_count"])
```

The returned structure is a normalized metadata summary, not a replayable trace. This first importer does not prove that a trace is authentic, complete, or unmodified. It is an offline import utility, not an agent connection adapter.


## Optional tool-usage audit

By default, the importer continues to discard all span attributes. Call
`load_otlp_json(path, include_tool_metadata=True)` only when tool auditing is
needed. In that opt-in mode it retains a small allowlist of bounded string
fields: `gen_ai.tool.name`, `mcp.tool.name`, `tool.name`,
`gen_ai.operation.name`, and `mcp.method`. It still discards arguments,
prompts, tool results, and every other attribute value.

The `evaluate_tool_usage_policy(trace, allowed_tools=...)` helper compares
observed tool names against an explicit allowlist. A known tool-call operation
without a tool name is a violation. If the trace contains no observable tool
metadata, the result is indeterminate, not a pass.

This is an audit of metadata present in an imported trace, not proof that all
tool actions were captured. Different agent frameworks emit different
attributes, and the importer does not infer tool calls from arbitrary span
names.
