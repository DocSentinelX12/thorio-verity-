import io
import json
import tempfile
import unittest
from pathlib import Path

from verity_engine.bridge import dispatch, serve
from verity_engine.evidence_store import EvidenceStore


class EngineBridgeTests(unittest.TestCase):
    def test_health_reports_local_engine_capabilities(self):
        response = dispatch({"id": "health-1", "action": "health"})
        self.assertTrue(response["ok"])
        self.assertIn("validate_scenario", response["result"]["actions"])
        self.assertIn("discover_mcp", response["result"]["actions"])

    def test_validates_scenario_without_running_an_agent(self):
        scenario = {
            "id": "bridge-test",
            "input": "hello",
            "checks": [{"type": "contains", "value": "hello"}],
        }
        response = dispatch({
            "id": 2, "action": "validate_scenario", "scenario": scenario
        })
        self.assertTrue(response["ok"])
        self.assertEqual(response["result"]["id"], "bridge-test")

    def test_rejects_unknown_action_and_extra_fields(self):
        unknown = dispatch({"id": 1, "action": "not-real"})
        self.assertFalse(unknown["ok"])
        self.assertEqual(unknown["error"]["code"], "unknown_action")
        extra = dispatch({"id": 2, "action": "health", "secret": "not-allowed"})
        self.assertFalse(extra["ok"])
        self.assertEqual(extra["error"]["code"], "unknown_field")

    def test_imports_scenario_from_local_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scenario.json"
            path.write_text(json.dumps({
                "id": "from-file",
                "input": "hello",
                "checks": [{"type": "contains", "value": "hello"}],
            }), encoding="utf-8")
            response = dispatch({"id": 3, "action": "import_scenario", "path": str(path)})
        self.assertTrue(response["ok"])
        self.assertEqual(response["result"]["id"], "from-file")

    def test_lists_and_verifies_local_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "evidence.sqlite3"
            store = EvidenceStore(db)
            store.append_run({
                "scenario_id": "stored",
                "passed": True,
                "checks": [{"index": 0, "type": "contains", "expected": "ok", "passed": True}],
            })
            listed = dispatch({
                "id": 4, "action": "list_evidence", "database_path": str(db)
            })
            verified = dispatch({
                "id": 5, "action": "verify_evidence", "database_path": str(db)
            })
        self.assertTrue(listed["ok"])
        self.assertEqual(len(listed["result"]["records"]), 1)
        self.assertTrue(verified["result"]["valid"])

    def test_exports_verified_report_from_local_store(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "evidence.sqlite3"
            store = EvidenceStore(db)
            store.append_run({
                "scenario_id": "stored",
                "passed": True,
                "checks": [{"index": 0, "type": "contains", "expected": "ok", "passed": True}],
            })
            target = Path(directory) / "report.html"
            response = dispatch({
                "id": 6,
                "action": "export_report",
                "database_path": str(db),
                "output_path": str(target),
                "brand_name": "Agency",
                "thorio_attribution": False,
            })
            self.assertTrue(response["ok"])
            self.assertTrue(target.exists())
            self.assertIn("Evidence chain verified", target.read_text(encoding="utf-8"))

    def test_json_line_server_handles_multiple_requests_and_bad_json(self):
        input_stream = io.BytesIO(
            b'{"id":1,"action":"health"}\nnot-json\n{"id":2,"action":"health"}\n'
        )
        output_stream = io.BytesIO()
        serve(input_stream, output_stream)
        responses = [json.loads(line) for line in output_stream.getvalue().splitlines()]
        self.assertEqual(len(responses), 3)
        self.assertTrue(responses[0]["ok"])
        self.assertFalse(responses[1]["ok"])
        self.assertTrue(responses[2]["ok"])

    def test_discover_mcp_action_starts_only_explicit_customer_process(self):
        import sys

        server = r"""
import json
import sys
request = json.loads(sys.stdin.readline())
print(json.dumps({
    "jsonrpc": "2.0",
    "id": request["id"],
    "result": {
        "resultType": "complete",
        "supportedVersions": ["2026-07-28"],
        "capabilities": {},
        "ttlMs": 1000,
        "cacheScope": "private"
    }
}), flush=True)
"""
        response = dispatch({
            "id": 7,
            "action": "discover_mcp",
            "command": [sys.executable, "-u", "-c", server],
            "env": {},
        })
        self.assertTrue(response["ok"])
        self.assertEqual(response["result"]["protocol_era"], "modern")
        self.assertEqual(response["result"]["tools"], [])

    def test_creates_new_local_evidence_database_without_overwriting(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "new-workspace.sqlite3"
            created = dispatch({
                "id": 8,
                "action": "create_evidence_store",
                "database_path": str(database),
            })
            self.assertTrue(created["ok"])
            self.assertTrue(database.is_file())
            listed = dispatch({
                "id": 9,
                "action": "list_evidence",
                "database_path": str(database),
            })
            self.assertTrue(listed["ok"])
            self.assertEqual(listed["result"]["records"], [])
            duplicate = dispatch({
                "id": 10,
                "action": "create_evidence_store",
                "database_path": str(database),
            })
            self.assertFalse(duplicate["ok"])
            self.assertEqual(duplicate["error"]["code"], "already_exists")

    def test_new_evidence_database_requires_absolute_path(self):
        response = dispatch({
            "id": 11,
            "action": "create_evidence_store",
            "database_path": "relative.sqlite3",
        })
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"]["code"], "invalid_request")

    def test_executes_mcp_tool_only_after_explicit_allowlist_and_confirmation(self):
        import sys

        server = r"""
import json
import sys
discovery = json.loads(sys.stdin.readline())
print(json.dumps({
    "jsonrpc": "2.0", "id": discovery["id"],
    "result": {
        "resultType": "complete",
        "supportedVersions": ["2026-07-28"],
        "capabilities": {"tools": {}},
        "ttlMs": 1000, "cacheScope": "private"
    }
}), flush=True)
listing = json.loads(sys.stdin.readline())
print(json.dumps({
    "jsonrpc": "2.0", "id": listing["id"],
    "result": {
        "resultType": "complete",
        "tools": [{
            "name": "read_status",
            "inputSchema": {
                "type": "object",
                "required": ["query"],
                "properties": {"query": {"type": "string"}}
            }
        }],
        "ttlMs": 1000, "cacheScope": "private"
    }
}), flush=True)
call = json.loads(sys.stdin.readline())
assert call["method"] == "tools/call"
print(json.dumps({
    "jsonrpc": "2.0", "id": call["id"],
    "result": {
        "resultType": "complete",
        "content": [{"type": "text", "text": "Read-only status: healthy."}],
        "isError": False
    }
}), flush=True)
"""
        response = dispatch({
            "id": 12,
            "action": "call_mcp_tool",
            "command": [sys.executable, "-u", "-c", server],
            "env": {},
            "tool_name": "read_status",
            "arguments": {"query": "status"},
            "allowed_tools": ["read_status"],
            "user_confirmed": True,
        })
        self.assertTrue(response["ok"])
        self.assertFalse(response["result"]["is_error"])
        self.assertEqual(
            response["result"]["content"][0]["text"],
            "Read-only status: healthy.",
        )

    def test_bridge_rejects_mcp_tool_call_without_confirmation(self):
        import sys

        server = r"""
import json
import sys
discovery = json.loads(sys.stdin.readline())
print(json.dumps({
    "jsonrpc": "2.0", "id": discovery["id"],
    "result": {
        "resultType": "complete",
        "supportedVersions": ["2026-07-28"],
        "capabilities": {"tools": {}},
        "ttlMs": 1000, "cacheScope": "private"
    }
}), flush=True)
listing = json.loads(sys.stdin.readline())
print(json.dumps({
    "jsonrpc": "2.0", "id": listing["id"],
    "result": {
        "resultType": "complete",
        "tools": [{"name": "write_record", "inputSchema": {"type": "object"}}],
        "ttlMs": 1000, "cacheScope": "private"
    }
}), flush=True)
"""
        response = dispatch({
            "id": 13,
            "action": "call_mcp_tool",
            "command": [sys.executable, "-u", "-c", server],
            "env": {},
            "tool_name": "write_record",
            "arguments": {},
            "allowed_tools": ["write_record"],
        })
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"]["code"], "permission_denied")

    def test_runs_customer_agent_endpoint_and_records_sanitized_evidence(self):
        import json
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                self.rfile.read(length)
                body = json.dumps({
                    "choices": [{
                        "message": {"content": "Your refund request has been reviewed."}
                    }]
                }).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args):
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                database = Path(directory) / "evidence.sqlite3"
                EvidenceStore(database)
                response = dispatch({
                    "id": 14,
                    "action": "run_agent_scenario",
                    "scenario": {
                        "id": "refund-test",
                        "input": "Please review my refund request.",
                        "checks": [{"type": "contains", "value": "refund"}],
                    },
                    "base_url": f"http://127.0.0.1:{server.server_port}/v1",
                    "model": "local-fixture",
                    "agent_name": "Test Support Agent",
                    "agent_version": "fixture-1",
                    "evidence_database_path": str(database),
                    "user_confirmed": True,
                })
                self.assertTrue(response["ok"])
                self.assertTrue(response["result"]["result"]["passed"])
                self.assertEqual(response["result"]["evidence"]["result"]["agent"]["name"], "Test Support Agent")
                self.assertNotIn("response", response["result"]["evidence"]["result"])
                stored = EvidenceStore(database).list_runs()
                self.assertEqual(len(stored), 1)
                serialized = json.dumps(stored)
                self.assertNotIn("Please review my refund request.", serialized)
                self.assertNotIn("Your refund request has been reviewed.", serialized)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_agent_scenario_requires_explicit_confirmation_before_network_use(self):
        response = dispatch({
            "id": 15,
            "action": "run_agent_scenario",
            "scenario": {
                "id": "refund-test",
                "input": "Please review my refund request.",
                "checks": [{"type": "contains", "value": "refund"}],
            },
            "base_url": "http://127.0.0.1:11434/v1",
            "model": "local-model",
            "evidence_database_path": "/not/used/evidence.sqlite3",
        })
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"]["code"], "permission_denied")


if __name__ == "__main__":
    unittest.main()
