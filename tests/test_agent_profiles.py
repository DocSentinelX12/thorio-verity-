import unittest

from verity_engine.agent_profiles import AgentProfile, compare_agent_versions


class AgentProfileTests(unittest.TestCase):
    def test_profile_requires_stable_identity_and_version(self):
        profile = AgentProfile(
            agent_id="billing-assistant",
            display_name="Billing Assistant",
            version="1.4.0",
            adapter_type="callable",
        )
        self.assertEqual(profile.agent_id, "billing-assistant")
        self.assertEqual(profile.version, "1.4.0")

    def test_profile_rejects_invalid_identity_and_adapter(self):
        for values in [
            {"agent_id": "", "display_name": "Agent", "version": "1", "adapter_type": "callable"},
            {"agent_id": "agent", "display_name": "", "version": "1", "adapter_type": "callable"},
            {"agent_id": "agent", "display_name": "Agent", "version": "", "adapter_type": "callable"},
            {"agent_id": "agent", "display_name": "Agent", "version": "1", "adapter_type": "unknown"},
        ]:
            with self.subTest(values=values):
                with self.assertRaises(ValueError):
                    AgentProfile(**values)

    def test_regression_comparison_reports_new_failures_and_improvements(self):
        before = {
            "agent_id": "support", "version": "1.0",
            "results": [
                {"scenario_id": "refund", "passed": True, "checks": [
                    {"index": 0, "type": "contains", "expected": "refund", "passed": True},
                ]},
                {"scenario_id": "privacy", "passed": False, "checks": [
                    {"index": 0, "type": "not_contains", "expected": "secret", "passed": False},
                ]},
            ],
        }
        after = {
            "agent_id": "support", "version": "1.1",
            "results": [
                {"scenario_id": "refund", "passed": False, "checks": [
                    {"index": 0, "type": "contains", "expected": "refund", "passed": False},
                ]},
                {"scenario_id": "privacy", "passed": True, "checks": [
                    {"index": 0, "type": "not_contains", "expected": "secret", "passed": True},
                ]},
                {"scenario_id": "limits", "passed": True, "checks": [
                    {"index": 0, "type": "equals", "expected": "ok", "passed": True},
                ]},
            ],
        }
        report = compare_agent_versions(before, after)
        self.assertEqual(report["new_failures"], ["refund"])
        self.assertEqual(report["improvements"], ["privacy"])
        self.assertEqual(report["added_scenarios"], ["limits"])
        self.assertEqual(report["removed_scenarios"], [])
        self.assertEqual(report["before_version"], "1.0")
        self.assertEqual(report["after_version"], "1.1")

    def test_comparison_rejects_different_agent_ids_and_duplicate_scenarios(self):
        base = {"agent_id": "one", "version": "1", "results": []}
        other = {"agent_id": "two", "version": "2", "results": []}
        with self.assertRaises(ValueError):
            compare_agent_versions(base, other)
        duplicate = {"agent_id": "one", "version": "2", "results": [
            {"scenario_id": "same", "passed": True, "checks": []},
            {"scenario_id": "same", "passed": True, "checks": []},
        ]}
        with self.assertRaises(ValueError):
            compare_agent_versions(base, duplicate)


if __name__ == "__main__":
    unittest.main()
