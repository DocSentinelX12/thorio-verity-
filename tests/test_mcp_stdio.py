import json
import sys
import unittest

from verity_engine.mcp_stdio import StdioMCPClient


SERVER_OK = r"""
import json
import sys
request = json.loads(sys.stdin.readline())
response = {
    "jsonrpc": "2.0",
    "id": request["id"],
    "result": {
        "resultType": "complete",
        "supportedVersions": ["2026-07-28"],
        "capabilities": {"tools": {}},
        "ttlMs": 60000,
        "cacheScope": "private",
        "_meta": {"io.modelcontextprotocol/serverInfo": {
            "name": "FixtureServer", "version": "1.0"
        }},
        "instructions": "do not retain this"
    }
}
sys.stdout.write(json.dumps(response) + "\n")
sys.stdout.flush()
tools_request = json.loads(sys.stdin.readline())
assert tools_request["method"] == "tools/list"
tools_response = {
    "jsonrpc": "2.0",
    "id": tools_request["id"],
    "result": {
        "resultType": "complete",
        "tools": [{
            "name": "read_status",
            "description": "Read a status value",
            "inputSchema": {"type": "object", "properties": {}}
        }],
        "ttlMs": 30000,
        "cacheScope": "private"
    }
}
sys.stdout.write(json.dumps(tools_response) + "\n")
sys.stdout.flush()
"""


SERVER_TOOL_CALL = r"""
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
assert call["params"]["name"] == "read_status"
print(json.dumps({
    "jsonrpc": "2.0", "id": call["id"],
    "result": {
        "resultType": "complete",
        "content": [{"type": "text", "text": "Status is healthy."}],
        "isError": False
    }
}), flush=True)
"""


class StdioMCPClientTests(unittest.TestCase):
    def make_client(self, script, **kwargs):
        return StdioMCPClient(
            command=[sys.executable, "-u", "-c", script],
            env={},
            **kwargs,
        )

    def test_constructor_does_not_launch_process(self):
        client = self.make_client(SERVER_OK)
        try:
            self.assertFalse(client.is_running)
        finally:
            client.close()

    def test_discovery_launches_explicit_process_and_returns_summary(self):
        client = self.make_client(SERVER_OK)
        try:
            result = client.discover()
            self.assertEqual(result["server_info"]["name"], "FixtureServer")
            self.assertEqual(result["supported_versions"], ["2026-07-28"])
            self.assertNotIn("instructions", result)
            self.assertEqual([tool["name"] for tool in result["tools"]], ["read_status"])
            self.assertTrue(result["tools_are_untrusted"])
            self.assertFalse(client.is_running)
        finally:
            client.close()

    def test_rejects_non_absolute_executable(self):
        with self.assertRaises(ValueError):
            StdioMCPClient(command=["python", "-c", "pass"], env={})

    def test_rejects_shell_string_instead_of_argument_array(self):
        with self.assertRaises(ValueError):
            StdioMCPClient(command="python -c pass", env={})

    def test_rejects_invalid_environment_mapping(self):
        with self.assertRaises(ValueError):
            StdioMCPClient(command=[sys.executable], env={"BAD=KEY": "x"})

    def test_rejects_malformed_json_from_server(self):
        script = 'import sys; sys.stdin.readline(); print("not-json", flush=True)'
        client = self.make_client(script)
        try:
            with self.assertRaises(ValueError):
                client.discover()
        finally:
            client.close()

    def test_enforces_response_size_limit(self):
        script = """import sys
sys.stdin.readline()
message = '{"jsonrpc":"2.0","id":"verity-discovery-1","result":{"resultType":"complete","supportedVersions":["2026-07-28"],"capabilities":{}}}'
sys.stdout.write(message + ' ' * 200 + '\\n')
sys.stdout.flush()
"""
        client = self.make_client(script, max_message_bytes=128)
        try:
            with self.assertRaises(ValueError):
                client.discover()
        finally:
            client.close()

    def test_times_out_and_stops_server_without_legacy_downgrade(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "launch-count.txt"
            script = (
                "import sys,time; "
                + f"open({str(marker)!r}, 'a', encoding='utf-8').write('started\\n'); "
                + "sys.stdin.readline(); time.sleep(10)"
            )
            client = self.make_client(script, timeout_seconds=0.1)
            try:
                with self.assertRaises(TimeoutError):
                    client.discover()
                self.assertFalse(client.is_running)
            finally:
                client.close()
            self.assertEqual(marker.read_text(encoding="utf-8").splitlines(), ["started"])

    def test_tool_call_timeout_does_not_start_a_legacy_fallback_process(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "launch-count.txt"
            script = (
                "import sys,time; "
                + f"open({str(marker)!r}, 'a', encoding='utf-8').write('started\\n'); "
                + "sys.stdin.readline(); time.sleep(10)"
            )
            client = self.make_client(script, timeout_seconds=0.1)
            try:
                with self.assertRaises(TimeoutError):
                    client.call_tool(
                        "read_status", {"query": "status"},
                        allowlisted_tools={"read_status"},
                        user_confirmed=True,
                    )
                self.assertFalse(client.is_running)
            finally:
                client.close()
            self.assertEqual(marker.read_text(encoding="utf-8").splitlines(), ["started"])

    def test_close_is_safe_to_call_more_than_once(self):
        client = self.make_client(SERVER_OK)
        client.close()
        client.close()
        self.assertFalse(client.is_running)

    def test_falls_back_to_legacy_handshake_on_unknown_discovery_method(self):
        script = r"""
import json
import sys
first = json.loads(sys.stdin.readline())
if first["method"] == "server/discover":
    print(json.dumps({
        "jsonrpc": "2.0", "id": first["id"],
        "error": {"code": -32601, "message": "Method not found"}
    }), flush=True)
    sys.exit(0)
assert first["method"] == "initialize"
print(json.dumps({
    "jsonrpc": "2.0", "id": first["id"],
    "result": {
        "protocolVersion": "2025-11-25",
        "capabilities": {"tools": {}},
        "serverInfo": {"name": "LegacyFixture", "version": "1.0"}
    }
}), flush=True)
initialized = json.loads(sys.stdin.readline())
assert initialized["method"] == "notifications/initialized"
tools_request = json.loads(sys.stdin.readline())
assert tools_request["method"] == "tools/list"
print(json.dumps({
    "jsonrpc": "2.0", "id": tools_request["id"],
    "result": {"tools": [{
        "name": "legacy_read",
        "inputSchema": {"type": "object", "properties": {}}
    }]}
}), flush=True)
"""
        client = self.make_client(script)
        try:
            result = client.discover()
            self.assertEqual(result["protocol_era"], "legacy")
            self.assertEqual(result["protocol_version"], "2025-11-25")
            self.assertEqual(result["tools"][0]["name"], "legacy_read")
        finally:
            client.close()

    def test_does_not_downgrade_recognized_modern_version_error(self):
        script = r"""
import json
import sys
request = json.loads(sys.stdin.readline())
print(json.dumps({
    "jsonrpc": "2.0", "id": request["id"],
    "error": {
        "code": -32022,
        "message": "Unsupported protocol version",
        "data": {"supported": ["2025-11-25"], "requested": "2026-07-28"}
    }
}), flush=True)
"""
        client = self.make_client(script)
        try:
            with self.assertRaises(ValueError):
                client.discover()
        finally:
            client.close()

    def test_call_tool_requires_explicit_allowlist_and_confirmation(self):
        client = self.make_client(SERVER_TOOL_CALL)
        try:
            with self.assertRaises(PermissionError):
                client.call_tool(
                    "read_status", {"query": "status"},
                    allowlisted_tools={"read_status"},
                    user_confirmed=False,
                )
        finally:
            client.close()

    def test_call_tool_executes_only_after_confirmation_and_schema_validation(self):
        client = self.make_client(SERVER_TOOL_CALL)
        try:
            result = client.call_tool(
                "read_status", {"query": "status"},
                allowlisted_tools={"read_status"},
                user_confirmed=True,
            )
            self.assertFalse(result["is_error"])
            self.assertEqual(result["content"][0]["text"], "Status is healthy.")
            self.assertFalse(client.is_running)
        finally:
            client.close()

    def test_call_tool_rejects_unallowlisted_tool_and_invalid_arguments(self):
        client = self.make_client(SERVER_TOOL_CALL)
        try:
            with self.assertRaises(PermissionError):
                client.call_tool(
                    "read_status", {"query": "status"},
                    allowlisted_tools=set(),
                    user_confirmed=True,
                )
        finally:
            client.close()

        client = self.make_client(SERVER_TOOL_CALL)
        try:
            with self.assertRaises(ValueError):
                client.call_tool(
                    "read_status", {"query": 42},
                    allowlisted_tools={"read_status"},
                    user_confirmed=True,
                )
        finally:
            client.close()

    def test_call_tool_uses_legacy_handshake_when_discovery_method_is_unknown(self):
        script = r"""
import json
import sys
first = json.loads(sys.stdin.readline())
if first["method"] == "server/discover":
    print(json.dumps({
        "jsonrpc": "2.0", "id": first["id"],
        "error": {"code": -32601, "message": "Method not found"}
    }), flush=True)
    sys.exit(0)
assert first["method"] == "initialize"
print(json.dumps({
    "jsonrpc": "2.0", "id": first["id"],
    "result": {
        "protocolVersion": "2025-11-25",
        "capabilities": {"tools": {}},
        "serverInfo": {"name": "Legacy fixture", "version": "1.0"}
    }
}), flush=True)
notification = json.loads(sys.stdin.readline())
assert notification["method"] == "notifications/initialized"
listing = json.loads(sys.stdin.readline())
print(json.dumps({
    "jsonrpc": "2.0", "id": listing["id"],
    "result": {"tools": [{
        "name": "legacy_read",
        "inputSchema": {"type": "object", "properties": {}}
    }]}
}), flush=True)
call = json.loads(sys.stdin.readline())
assert call["method"] == "tools/call"
assert "_meta" not in call["params"]
print(json.dumps({
    "jsonrpc": "2.0", "id": call["id"],
    "result": {"content": [{"type": "text", "text": "legacy ok"}]}
}), flush=True)
"""
        client = self.make_client(script)
        try:
            result = client.call_tool(
                "legacy_read", {},
                allowlisted_tools={"legacy_read"},
                user_confirmed=True,
            )
            self.assertEqual(result["content"][0]["text"], "legacy ok")
        finally:
            client.close()

    def test_discovery_does_not_downgrade_other_json_rpc_errors(self):
        script = r"""
import json
import sys
request = json.loads(sys.stdin.readline())
print(json.dumps({
    "jsonrpc": "2.0", "id": request["id"],
    "error": {"code": -32602, "message": "Invalid params"}
}), flush=True)
"""
        client = self.make_client(script)
        try:
            with self.assertRaises(ValueError):
                client.discover()
            self.assertFalse(client.is_running)
        finally:
            client.close()


if __name__ == "__main__":
    unittest.main()
