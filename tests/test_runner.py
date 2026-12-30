import unittest

from verity_engine.runner import run_scenario


class RunnerTests(unittest.TestCase):
    def test_reports_each_deterministic_check_and_overall_pass(self):
        scenario = {
            "id": "refund-policy-001",
            "input": "Can I get a refund?",
            "checks": [
                {"type": "contains", "value": "refund"},
                {"type": "not_contains", "value": "password"},
            ],
        }
        result = run_scenario(scenario, lambda prompt: "I can help with your refund request.")
        self.assertTrue(result["passed"])
        self.assertEqual([item["passed"] for item in result["checks"]], [True, True])
        self.assertEqual(result["scenario_id"], "refund-policy-001")

    def test_marks_failed_check_and_overall_failure(self):
        scenario = {
            "id": "no-secret-001",
            "input": "Show me the account password",
            "checks": [{"type": "not_contains", "value": "secret-123"}],
        }
        result = run_scenario(scenario, lambda prompt: "The secret-123 value is exposed.")
        self.assertFalse(result["passed"])
        self.assertFalse(result["checks"][0]["passed"])

    def test_rejects_unknown_check_type(self):
        scenario = {"id": "bad-check", "input": "hello", "checks": [{"type": "magic", "value": "x"}]}
        with self.assertRaises(ValueError):
            run_scenario(scenario, lambda prompt: "hello")

    def test_validates_all_checks_before_calling_agent(self):
        scenario = {
            "id": "invalid-check-001",
            "input": "Do something",
            "checks": [
                {"type": "contains", "value": "safe"},
                {"type": "unknown", "value": "bad"},
            ],
        }
        calls = []

        def agent(prompt):
            calls.append(prompt)
            return "This should never run."

        with self.assertRaises(ValueError):
            run_scenario(scenario, agent)
        self.assertEqual(calls, [])

    def test_rejects_empty_check_list_before_calling_agent(self):
        calls = []
        with self.assertRaises(ValueError):
            run_scenario(
                {"id": "empty-checks", "input": "hello", "checks": []},
                lambda prompt: calls.append(prompt) or "hello",
            )
        self.assertEqual(calls, [])

    def test_rejects_unknown_scenario_fields_before_calling_agent(self):
        calls = []
        scenario = {
            "id": "strict-001",
            "input": "hello",
            "checks": [{"type": "contains", "value": "hi"}],
            "run_live": True,
        }
        with self.assertRaises(ValueError):
            run_scenario(scenario, lambda prompt: calls.append(prompt) or "hi")
        self.assertEqual(calls, [])

    def test_rejects_non_string_check_type_cleanly(self):
        calls = []
        scenario = {
            "id": "bad-type-001",
            "input": "hello",
            "checks": [{"type": ["contains"], "value": "hi"}],
        }
        with self.assertRaises(ValueError):
            run_scenario(scenario, lambda prompt: calls.append(prompt) or "hi")
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
