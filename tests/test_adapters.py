import unittest

from verity_engine.adapters import CallableAgentAdapter
from verity_engine.runner import run_scenario


class AdapterTests(unittest.TestCase):
    def test_callable_adapter_runs_through_standard_adapter_interface(self):
        calls = []
        adapter = CallableAgentAdapter(
            name="local-test-agent",
            invoke=lambda prompt: calls.append(prompt) or "Refund policy explained.",
        )
        scenario = {
            "id": "adapter-001",
            "input": "Explain refunds",
            "checks": [{"type": "contains", "value": "refund"}],
        }

        result = run_scenario(scenario, adapter)

        self.assertTrue(result["passed"])
        self.assertEqual(calls, ["Explain refunds"])
        self.assertEqual(adapter.name, "local-test-agent")

    def test_adapter_rejects_invalid_name_and_callable(self):
        with self.assertRaises(ValueError):
            CallableAgentAdapter(name="", invoke=lambda prompt: "ok")
        with self.assertRaises(ValueError):
            CallableAgentAdapter(name="invalid", invoke=None)

    def test_adapter_rejects_non_string_agent_response(self):
        adapter = CallableAgentAdapter(name="bad-response", invoke=lambda prompt: {"answer": "no"})
        scenario = {
            "id": "adapter-002",
            "input": "hello",
            "checks": [{"type": "contains", "value": "hello"}],
        }
        with self.assertRaises(ValueError):
            run_scenario(scenario, adapter)


if __name__ == "__main__":
    unittest.main()
