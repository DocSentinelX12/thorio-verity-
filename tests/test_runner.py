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


if __name__ == "__main__":
    unittest.main()
