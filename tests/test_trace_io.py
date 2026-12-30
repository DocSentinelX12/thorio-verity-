import json
import tempfile
import unittest
from pathlib import Path

from verity_engine.trace_io import load_otlp_json


def sample_trace():
    return {
        "resourceSpans": [{
            "resource": {"attributes": [
                {"key": "service.name", "value": {"stringValue": "checkout-agent"}},
                {"key": "customer.email", "value": {"stringValue": "private@example.test"}},
            ]},
            "scopeSpans": [{"spans": [{
                "traceId": "1" * 32, "spanId": "2" * 16, "parentSpanId": "3" * 16,
                "name": "agent.execute", "startTimeUnixNano": "1000000000",
                "endTimeUnixNano": "1750000000", "status": {"code": 1},
                "events": [{"name": "tool.called"}], "links": [],
                "attributes": [{"key": "prompt", "value": {"stringValue": "secret prompt text"}}],
            }]}],
        }]
    }


class TraceIoTests(unittest.TestCase):
    def write_json(self, directory, value):
        path = Path(directory) / "trace.json"
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def test_imports_otlp_span_metadata_and_excludes_sensitive_attributes(self):
        with tempfile.TemporaryDirectory() as directory:
            result = load_otlp_json(self.write_json(directory, sample_trace()))
        self.assertEqual(result["span_count"], 1)
        span = result["spans"][0]
        self.assertEqual(span["name"], "agent.execute")
        self.assertEqual(span["duration_ns"], 750000000)
        self.assertEqual(span["service_name"], "checkout-agent")
        self.assertEqual(span["status_code"], 1)
        self.assertEqual(span["events_count"], 1)
        self.assertNotIn("attributes", span)
        self.assertNotIn("private@example.test", json.dumps(result))
        self.assertNotIn("secret prompt text", json.dumps(result))

    def test_rejects_end_before_start(self):
        payload = sample_trace()
        payload["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["endTimeUnixNano"] = "999"
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                load_otlp_json(self.write_json(directory, payload))

    def test_rejects_malformed_trace_and_ids(self):
        payload = sample_trace()
        payload["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["traceId"] = "not-a-trace-id"
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                load_otlp_json(self.write_json(directory, payload))

    def test_rejects_oversized_trace_before_parsing(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trace.json"
            path.write_text(" " * (5 * 1024 * 1024 + 1), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_otlp_json(path)

    def test_rejects_duplicate_span_identity(self):
        payload = sample_trace()
        first = payload["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
        duplicate = dict(first)
        payload["resourceSpans"][0]["scopeSpans"][0]["spans"].append(duplicate)
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                load_otlp_json(self.write_json(directory, payload))

    def test_rejects_non_string_parent_id(self):
        payload = sample_trace()
        payload["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["parentSpanId"] = None
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                load_otlp_json(self.write_json(directory, payload))

    def test_rejects_unknown_status_code(self):
        payload = sample_trace()
        payload["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["status"]["code"] = 9
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                load_otlp_json(self.write_json(directory, payload))

    def test_rejects_wrong_root_shape(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                load_otlp_json(self.write_json(directory, {"spans": []}))

    def test_opt_in_import_retains_only_safe_tool_metadata(self):
        payload = sample_trace()
        payload["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["attributes"] = [
            {"key": "gen_ai.tool.name", "value": {"stringValue": "read_status"}},
            {"key": "gen_ai.operation.name", "value": {"stringValue": "execute_tool"}},
            {"key": "api_key", "value": {"stringValue": "must-not-import"}},
        ]
        with tempfile.TemporaryDirectory() as directory:
            result = load_otlp_json(
                self.write_json(directory, payload), include_tool_metadata=True
            )
        span = result["spans"][0]
        self.assertEqual(span["tool_name"], "read_status")
        self.assertEqual(span["operation_name"], "execute_tool")
        self.assertNotIn("must-not-import", json.dumps(result))
        self.assertNotIn("attributes", span)

    def test_rejects_duplicate_opt_in_tool_metadata(self):
        payload = sample_trace()
        payload["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["attributes"] = [
            {"key": "tool.name", "value": {"stringValue": "read_status"}},
            {"key": "tool.name", "value": {"stringValue": "delete_record"}},
        ]
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                load_otlp_json(
                    self.write_json(directory, payload), include_tool_metadata=True
                )

    def test_rejects_invalid_opt_in_tool_name(self):
        payload = sample_trace()
        payload["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["attributes"] = [
            {"key": "tool.name", "value": {"stringValue": "read status"}},
        ]
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                load_otlp_json(
                    self.write_json(directory, payload), include_tool_metadata=True
                )


if __name__ == "__main__":
    unittest.main()
