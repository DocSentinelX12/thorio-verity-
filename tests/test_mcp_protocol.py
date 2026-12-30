import unittest

from verity_engine.mcp_protocol import (
    MCP_PROTOCOL_VERSION,
    build_discover_request,
    parse_discover_response,
)


class MCPProtocolTests(unittest.TestCase):
    def test_builds_modern_discovery_request_without_execution_methods(self):
        request = build_discover_request(7)
        self.assertEqual(request["jsonrpc"], "2.0")
        self.assertEqual(request["id"], 7)
        self.assertEqual(request["method"], "server/discover")
        metadata = request["params"]["_meta"]
        self.assertEqual(metadata["io.modelcontextprotocol/protocolVersion"], MCP_PROTOCOL_VERSION)
        self.assertEqual(metadata["io.modelcontextprotocol/clientInfo"]["name"], "Thorio Verity")
        self.assertNotIn("tools/call", request["method"])

    def test_parses_and_sanitizes_discovery_response(self):
        response = {
            "jsonrpc": "2.0",
            "id": 7,
            "result": {
                "resultType": "complete",
                "supportedVersions": [MCP_PROTOCOL_VERSION],
                "capabilities": {"tools": {"listChanged": True}, "resources": {}},
                "_meta": {
                    "io.modelcontextprotocol/serverInfo": {
                        "name": "Example server",
                        "version": "1.2.3",
                    }
                },
                "instructions": "Contains private operational details",
                "ttlMs": 1000,
                "cacheScope": "private",
            },
        }
        result = parse_discover_response(response, expected_id=7)
        self.assertEqual(result["server_info"], {"name": "Example server", "version": "1.2.3"})
        self.assertEqual(result["supported_versions"], [MCP_PROTOCOL_VERSION])
        self.assertEqual(result["capabilities"], {"tools": {"listChanged": True}, "resources": {}})
        self.assertNotIn("instructions", result)

    def test_rejects_response_id_mismatch(self):
        response = {
            "jsonrpc": "2.0",
            "id": "wrong",
            "result": {
                "resultType": "complete",
                "supportedVersions": [MCP_PROTOCOL_VERSION],
                "capabilities": {},
                "ttlMs": 1000,
                "cacheScope": "public",
            },
        }
        with self.assertRaises(ValueError):
            parse_discover_response(response, expected_id=7)

    def test_rejects_unsupported_or_malformed_versions(self):
        response = {
            "jsonrpc": "2.0",
            "id": 7,
            "result": {
                "resultType": "complete",
                "supportedVersions": ["not-a-version"],
                "capabilities": {},
                "ttlMs": 1000,
                "cacheScope": "public",
            },
        }
        with self.assertRaises(ValueError):
            parse_discover_response(response, expected_id=7)

    def test_rejects_json_rpc_errors(self):
        response = {"jsonrpc": "2.0", "id": 7, "error": {"code": -32601, "message": "unknown method"}}
        with self.assertRaises(ValueError):
            parse_discover_response(response, expected_id=7)

    def test_rejects_discovery_without_required_cache_metadata(self):
        response = {
            "jsonrpc": "2.0",
            "id": 7,
            "result": {
                "resultType": "complete",
                "supportedVersions": [MCP_PROTOCOL_VERSION],
                "capabilities": {},
            },
        }
        with self.assertRaises(ValueError):
            parse_discover_response(response, expected_id=7)

    def test_builds_tools_list_request_with_metadata(self):
        from verity_engine.mcp_protocol import build_list_tools_request

        request = build_list_tools_request("list-1", cursor="page-2")
        self.assertEqual(request["method"], "tools/list")
        self.assertEqual(request["params"]["cursor"], "page-2")
        self.assertEqual(
            request["params"]["_meta"]["io.modelcontextprotocol/protocolVersion"],
            MCP_PROTOCOL_VERSION,
        )

    def test_parses_tools_without_executing_them(self):
        from verity_engine.mcp_protocol import parse_list_tools_response

        response = {
            "jsonrpc": "2.0",
            "id": "list-1",
            "result": {
                "resultType": "complete",
                "tools": [{
                    "name": "read_status",
                    "title": "Read status",
                    "description": "Read-only status lookup",
                    "inputSchema": {"type": "object", "properties": {}},
                }],
                "ttlMs": 30000,
                "cacheScope": "private",
            },
        }
        result = parse_list_tools_response(response, expected_id="list-1")
        self.assertEqual(result["tools"][0]["name"], "read_status")
        self.assertTrue(result["tools_are_untrusted"])
        self.assertIsNone(result["next_cursor"])

    def test_rejects_duplicate_or_invalid_tool_names(self):
        from verity_engine.mcp_protocol import parse_list_tools_response

        response = {
            "jsonrpc": "2.0",
            "id": 1,
            "result": {
                "resultType": "complete",
                "tools": [
                    {"name": "same", "inputSchema": {"type": "object"}},
                    {"name": "same", "inputSchema": {"type": "object"}},
                ],
                "ttlMs": 1000,
                "cacheScope": "public",
            },
        }
        with self.assertRaises(ValueError):
            parse_list_tools_response(response, expected_id=1)

    def test_rejects_tool_schema_that_is_not_an_object_schema(self):
        from verity_engine.mcp_protocol import parse_list_tools_response

        response = {
            "jsonrpc": "2.0",
            "id": 1,
            "result": {
                "resultType": "complete",
                "tools": [{"name": "bad", "inputSchema": {"type": "string"}}],
                "ttlMs": 1000,
                "cacheScope": "public",
            },
        }
        with self.assertRaises(ValueError):
            parse_list_tools_response(response, expected_id=1)

    def test_builds_legacy_initialize_request(self):
        from verity_engine.mcp_protocol import build_legacy_initialize_request

        request = build_legacy_initialize_request(1)
        self.assertEqual(request["method"], "initialize")
        self.assertEqual(request["params"]["protocolVersion"], "2025-11-25")
        self.assertIn("clientInfo", request["params"])
        self.assertNotIn("_meta", request["params"])

    def test_parses_legacy_initialize_response(self):
        from verity_engine.mcp_protocol import parse_legacy_initialize_response

        response = {
            "jsonrpc": "2.0",
            "id": 1,
            "result": {
                "protocolVersion": "2025-11-25",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "Legacy fixture", "version": "2.0"},
            },
        }
        result = parse_legacy_initialize_response(response, expected_id=1)
        self.assertEqual(result["protocol_version"], "2025-11-25")
        self.assertEqual(result["server_info"]["name"], "Legacy fixture")

    def test_rejects_unrecognized_legacy_protocol_version(self):
        from verity_engine.mcp_protocol import parse_legacy_initialize_response

        response = {
            "jsonrpc": "2.0",
            "id": 1,
            "result": {
                "protocolVersion": "1900-01-01",
                "capabilities": {},
                "serverInfo": {"name": "Unknown", "version": "0"},
            },
        }
        with self.assertRaises(ValueError):
            parse_legacy_initialize_response(response, expected_id=1)

    def test_builds_legacy_initialized_notification(self):
        from verity_engine.mcp_protocol import build_legacy_initialized_notification

        self.assertEqual(
            build_legacy_initialized_notification(),
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
        )

    def test_parses_legacy_tools_list_without_modern_cache_fields(self):
        from verity_engine.mcp_protocol import parse_legacy_tools_list_response

        response = {
            "jsonrpc": "2.0",
            "id": 2,
            "result": {
                "tools": [{
                    "name": "legacy_lookup",
                    "inputSchema": {"type": "object", "properties": {}},
                }],
            },
        }
        result = parse_legacy_tools_list_response(response, expected_id=2)
        self.assertEqual(result["tools"][0]["name"], "legacy_lookup")
        self.assertTrue(result["tools_are_untrusted"])

    def test_rejects_boolean_response_id_when_integer_id_is_expected(self):
        response = {
            "jsonrpc": "2.0",
            "id": True,
            "result": {
                "resultType": "complete",
                "supportedVersions": [MCP_PROTOCOL_VERSION],
                "capabilities": {},
                "ttlMs": 1000,
                "cacheScope": "public",
            },
        }
        with self.assertRaises(ValueError):
            parse_discover_response(response, expected_id=1)

    def test_rejects_non_string_cache_scope_without_type_error(self):
        response = {
            "jsonrpc": "2.0",
            "id": 1,
            "result": {
                "resultType": "complete",
                "supportedVersions": [MCP_PROTOCOL_VERSION],
                "capabilities": {},
                "ttlMs": 1000,
                "cacheScope": {},
            },
        }
        with self.assertRaises(ValueError):
            parse_discover_response(response, expected_id=1)

    def test_rejects_impossible_calendar_date_as_protocol_version(self):
        response = {
            "jsonrpc": "2.0",
            "id": 7,
            "result": {
                "resultType": "complete",
                "supportedVersions": ["2026-19-45"],
                "capabilities": {},
                "ttlMs": 1000,
                "cacheScope": "private",
            },
        }
        with self.assertRaises(ValueError):
            parse_discover_response(response, expected_id=7)

    def test_parses_modern_tool_call_result_and_sanitizes_non_text_blocks(self):
        from verity_engine.mcp_protocol import parse_tool_call_response

        response = {
            "jsonrpc": "2.0",
            "id": "call-1",
            "result": {
                "resultType": "complete",
                "content": [
                    {"type": "text", "text": "The operation completed."},
                    {"type": "image", "data": "large-base64-payload"},
                ],
                "isError": False,
                "structuredContent": {"ok": True, "count": 2},
            },
        }
        result = parse_tool_call_response(response, expected_id="call-1")
        self.assertFalse(result["is_error"])
        self.assertEqual(result["content"], [
            {"type": "text", "text": "The operation completed."},
            {"type": "image"},
        ])
        self.assertEqual(result["structured_content"], {"ok": True, "count": 2})
        self.assertNotIn("large-base64-payload", str(result))

    def test_parses_legacy_tool_call_result_without_result_type(self):
        from verity_engine.mcp_protocol import parse_tool_call_response

        response = {
            "jsonrpc": "2.0",
            "id": 4,
            "result": {
                "content": [{"type": "text", "text": "legacy result"}],
            },
        }
        result = parse_tool_call_response(response, expected_id=4)
        self.assertEqual(result["result_type"], "complete")
        self.assertFalse(result["is_error"])

    def test_preserves_tool_execution_error_as_result_not_protocol_failure(self):
        from verity_engine.mcp_protocol import parse_tool_call_response

        response = {
            "jsonrpc": "2.0",
            "id": 4,
            "result": {
                "resultType": "complete",
                "content": [{"type": "text", "text": "The requested action was denied."}],
                "isError": True,
            },
        }
        result = parse_tool_call_response(response, expected_id=4)
        self.assertTrue(result["is_error"])
        self.assertEqual(result["content"][0]["text"], "The requested action was denied.")

    def test_rejects_malformed_or_unbounded_tool_call_results(self):
        from verity_engine.mcp_protocol import parse_tool_call_response

        malformed = [
            {"jsonrpc": "2.0", "id": 4, "result": {"resultType": "input_required", "content": []}},
            {"jsonrpc": "2.0", "id": 4, "result": {"resultType": "complete", "content": "not-list"}},
            {"jsonrpc": "2.0", "id": 4, "result": {"resultType": "complete", "content": [{"type": "text", "text": 7}]}},
            {"jsonrpc": "2.0", "id": 4, "result": {"resultType": "complete", "content": [], "isError": "false"}},
            {"jsonrpc": "2.0", "id": 4, "result": {"resultType": "complete", "content": [{"type": "text", "text": "x" * 600000}]}},
        ]
        for response in malformed:
            with self.subTest(response=response):
                with self.assertRaises(ValueError):
                    parse_tool_call_response(response, expected_id=4)

    def test_rejects_tool_call_response_id_mismatch_and_protocol_error(self):
        from verity_engine.mcp_protocol import parse_tool_call_response

        with self.assertRaises(ValueError):
            parse_tool_call_response(
                {"jsonrpc": "2.0", "id": "other", "result": {"resultType": "complete", "content": []}},
                expected_id="call-1",
            )
        with self.assertRaises(ValueError):
            parse_tool_call_response(
                {"jsonrpc": "2.0", "id": "call-1", "error": {"code": -32602, "message": "bad args"}},
                expected_id="call-1",
            )


if __name__ == "__main__":
    unittest.main()
