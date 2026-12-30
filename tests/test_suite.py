import tempfile
import unittest
from pathlib import Path

from verity_engine.agent_profiles import AgentProfile
from verity_engine.evidence_store import EvidenceStore
from verity_engine.suite import run_agent_suite


class AgentSuiteTests(unittest.TestCase):
    def setUp(self):
        self.profile = AgentProfile("support-agent", "Support Agent", "1.0.0", "callable")

    def test_runs_suite_and_returns_versioned_evidence_snapshot(self):
        scenarios = [
            {"id": "refund", "input": "refund", "checks": [{"type": "contains", "value": "refund"}]},
            {"id": "privacy", "input": "private data", "checks": [{"type": "not_contains", "value": "password"}]},
        ]
        calls = []
        def agent(prompt):
            calls.append(prompt)
            return "I can help with a refund. No secret is shared."
        with tempfile.TemporaryDirectory() as directory:
            store = EvidenceStore(Path(directory) / "evidence.sqlite3")
            snapshot = run_agent_suite(self.profile, scenarios, agent, store)
            self.assertEqual(calls, ["refund", "private data"])
            self.assertEqual(snapshot["agent_id"], "support-agent")
            self.assertEqual(snapshot["version"], "1.0.0")
            self.assertEqual(len(snapshot["results"]), 2)
            self.assertTrue(all(item["passed"] for item in snapshot["results"]))
            self.assertTrue(store.verify_chain()["valid"])
            self.assertEqual(len(store.list_runs()), 2)

    def test_rejects_duplicate_scenario_ids_before_running_agent(self):
        scenario = {"id": "same", "input": "hello", "checks": [{"type": "contains", "value": "hi"}]}
        calls = []
        with tempfile.TemporaryDirectory() as directory:
            store = EvidenceStore(Path(directory) / "evidence.sqlite3")
            with self.assertRaises(ValueError):
                run_agent_suite(self.profile, [scenario, scenario], lambda p: calls.append(p) or "hi", store)
        self.assertEqual(calls, [])

    def test_rejects_invalid_scenario_before_any_agent_call(self):
        good = {"id": "good", "input": "hello", "checks": [{"type": "contains", "value": "hi"}]}
        bad = {"id": "bad", "input": "hello", "checks": []}
        calls = []
        with tempfile.TemporaryDirectory() as directory:
            store = EvidenceStore(Path(directory) / "evidence.sqlite3")
            with self.assertRaises(ValueError):
                run_agent_suite(self.profile, [good, bad], lambda p: calls.append(p) or "hi", store)
            self.assertEqual(store.list_runs(), [])
        self.assertEqual(calls, [])

    def test_empty_suite_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            store = EvidenceStore(Path(directory) / "evidence.sqlite3")
            with self.assertRaises(ValueError):
                run_agent_suite(self.profile, [], lambda p: "ok", store)


if __name__ == "__main__":
    unittest.main()
