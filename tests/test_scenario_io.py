import json
import tempfile
import unittest
from pathlib import Path

from verity_engine.scenario_io import load_scenario


class ScenarioIoTests(unittest.TestCase):
    def test_loads_valid_scenario_json(self):
        scenario = {
            "id": "portable-001",
            "input": "Hello",
            "checks": [{"type": "contains", "value": "hello"}],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scenario.json"
            path.write_text(json.dumps(scenario), encoding="utf-8")
            self.assertEqual(load_scenario(path), scenario)

    def test_rejects_invalid_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "broken.json"
            path.write_text("{not valid json", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_scenario(path)

    def test_rejects_invalid_scenario_structure(self):
        scenario = {"id": "bad", "input": "Hello", "checks": [{"type": "unknown", "value": "x"}]}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scenario.json"
            path.write_text(json.dumps(scenario), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_scenario(path)

    def test_rejects_files_over_one_megabyte(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "large.json"
            path.write_text(" " * (1024 * 1024 + 1), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_scenario(path)


if __name__ == "__main__":
    unittest.main()
