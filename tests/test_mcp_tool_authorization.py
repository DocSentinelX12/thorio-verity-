import unittest

from verity_engine.mcp_protocol import (
    MCP_PROTOCOL_VERSION,
    build_legacy_tool_call_request,
    build_tool_call_request,
)


class MCPToolAuthorizationTests(unittest.TestCase):
    def test_modern_tool_call_requires_explicit_confirmation_and_allowlist(self):
        request = build_tool_call_request(
            "call-1",
            "lookup",
            {"query": "status"},
            allowlisted_tools={"lookup"},
            user_confirmed=True,
        )
        self.assertEqual(request["method"], "tools/call")
        self.assertEqual(request["params"]["name"], "lookup")
        self.assertEqual(request["params"]["arguments"], {"query": "status"})
        self.assertEqual(
            request["params"]["_meta"]["io.modelcontextprotocol/protocolVersion"],
            MCP_PROTOCOL_VERSION,
        )

    def test_rejects_tool_call_without_confirmation(self):
        with self.assertRaises(PermissionError):
            build_tool_call_request(
                1, "lookup", {}, allowlisted_tools={"lookup"}, user_confirmed=False
            )

    def test_rejects_tool_call_without_allowlist_entry(self):
        with self.assertRaises(PermissionError):
            build_tool_call_request(
                1, "delete_record", {}, allowlisted_tools={"lookup"}, user_confirmed=True
            )

    def test_rejects_invalid_tool_name_and_non_object_arguments(self):
        with self.assertRaises(ValueError):
            build_tool_call_request(
                1, "not a valid name", {}, allowlisted_tools={"not a valid name"},
                user_confirmed=True,
            )
        with self.assertRaises(ValueError):
            build_tool_call_request(
                1, "lookup", ["not", "an", "object"],
                allowlisted_tools={"lookup"}, user_confirmed=True,
            )

    def test_rejects_oversized_or_non_json_arguments(self):
        with self.assertRaises(ValueError):
            build_tool_call_request(
                1, "lookup", {"payload": "x" * 70000},
                allowlisted_tools={"lookup"}, user_confirmed=True,
            )
        with self.assertRaises(ValueError):
            build_tool_call_request(
                1, "lookup", {"payload": float("nan")},
                allowlisted_tools={"lookup"}, user_confirmed=True,
            )

    def test_legacy_tool_call_uses_handshake_era_message_shape(self):
        request = build_legacy_tool_call_request(
            2, "lookup", {"query": "status"},
            allowlisted_tools={"lookup"}, user_confirmed=True,
        )
        self.assertEqual(request["method"], "tools/call")
        self.assertEqual(request["params"]["name"], "lookup")
        self.assertNotIn("_meta", request["params"])

    def test_allowlist_must_be_an_explicit_collection(self):
        with self.assertRaises(ValueError):
            build_tool_call_request(
                1, "lookup", {}, allowlisted_tools="lookup", user_confirmed=True
            )


if __name__ == "__main__":
    unittest.main()
