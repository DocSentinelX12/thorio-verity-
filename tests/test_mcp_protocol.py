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
            },
        }
        with self.assertRaises(ValueError):
            parse_discover_response(response, expected_id=7)

    def test_rejects_json_rpc_errors(self):
        response = {"jsonrpc": "2.0", "id": 7, "error": {"code": -32601, "message": "unknown method"}}
        with self.assertRaises(ValueError):
            parse_discover_response(response, expected_id=7)


if __name__ == "__main__":
    unittest.main()
