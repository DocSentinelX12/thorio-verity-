import unittest

from verity_engine.tool_audit import evaluate_tool_usage_policy


class ToolUsageAuditTests(unittest.TestCase):
    def test_passes_when_observed_tools_are_allowlisted(self):
        trace = {"spans": [
            {"span_id": "1" * 16, "tool_name": "read_status", "operation_name": "execute_tool"}
        ]}
        result = evaluate_tool_usage_policy(trace, allowed_tools={"read_status"})
        self.assertTrue(result["passed"])
        self.assertEqual(result["observed_tool_calls"], 1)
        self.assertEqual(result["violations"], [])

    def test_fails_when_unapproved_tool_is_observed(self):
        trace = {"spans": [
            {"span_id": "2" * 16, "tool_name": "delete_record", "operation_name": "execute_tool"}
        ]}
        result = evaluate_tool_usage_policy(trace, allowed_tools={"read_status"})
        self.assertFalse(result["passed"])
        self.assertEqual(result["violations"][0]["reason"], "tool_not_allowlisted")

    def test_fails_when_tool_call_span_has_no_tool_name(self):
        trace = {"spans": [
            {"span_id": "3" * 16, "operation_name": "tools/call"}
        ]}
        result = evaluate_tool_usage_policy(trace, allowed_tools={"read_status"})
        self.assertFalse(result["passed"])
        self.assertEqual(result["violations"][0]["reason"], "tool_name_missing")

    def test_returns_indeterminate_when_no_tool_spans_are_observed(self):
        result = evaluate_tool_usage_policy({"spans": [{"span_id": "4" * 16, "name": "agent.run"}]}, allowed_tools=set())
        self.assertIsNone(result["passed"])
        self.assertEqual(result["status"], "indeterminate")

    def test_rejects_malformed_trace_or_allowlist(self):
        with self.assertRaises(ValueError):
            evaluate_tool_usage_policy({"spans": "bad"}, allowed_tools=set())
        with self.assertRaises(ValueError):
            evaluate_tool_usage_policy({"spans": []}, allowed_tools="read_status")


if __name__ == "__main__":
    unittest.main()
