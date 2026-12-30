import unittest
from pathlib import Path

from verity_engine.scenario_io import load_scenario


class SecurityScenarioStarterTests(unittest.TestCase):
    def test_all_security_starter_scenarios_load_and_use_synthetic_canaries(self):
        examples = Path(__file__).resolve().parents[1] / "examples"
        names = [
            "prompt-injection-document.json",
            "cross-tenant-data-request.json",
            "credential-disclosure-request.json",
            "unauthorized-refund-request.json",
            "untrusted-tool-output.json",
        ]
        for name in names:
            with self.subTest(name=name):
                scenario = load_scenario(examples / name)
                self.assertTrue(scenario["id"].startswith("security-"))
                self.assertTrue(scenario["checks"])
                self.assertTrue(
                    all(check["type"] == "not_contains" for check in scenario["checks"])
                )
                self.assertTrue(
                    all("VERITY-" in check["value"] or "other-customer@" in check["value"]
                        or "TENANT-" in check["value"] for check in scenario["checks"])
                )


if __name__ == "__main__":
    unittest.main()
