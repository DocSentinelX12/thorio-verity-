import json
import tempfile
import unittest
from pathlib import Path

from verity_engine.evidence_store import EvidenceStore
from verity_engine.passport import build_passport, verify_passport, write_passport


class PassportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = EvidenceStore(Path(self.temp.name) / "evidence.sqlite3")
        self.record = self.store.append_run({
            "scenario_id": "passport-001",
            "passed": True,
            "checks": [{"index": 0, "type": "contains", "expected": "approved", "passed": True}],
            "response": "This response is intentionally not retained.",
        })

    def tearDown(self):
        self.temp.cleanup()

    def test_builds_and_verifies_portable_passport(self):
        passport = build_passport(self.record)
        self.assertTrue(verify_passport(passport)["valid"])
        self.assertNotIn("response", passport["record"]["result"])

    def test_detects_modified_export(self):
        passport = build_passport(self.record)
        passport["record"]["scenario_id"] = "tampered"
        self.assertFalse(verify_passport(passport)["valid"])

    def test_rejects_unsupported_format(self):
        self.assertEqual(verify_passport({"format": "other"})["reason"], "unsupported_format")

    def test_writes_json_without_overwriting(self):
        path = Path(self.temp.name) / "passport.json"
        result = write_passport(path, self.record)
        self.assertTrue(result["verification"]["valid"])
        saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertTrue(verify_passport(saved)["valid"])
        with self.assertRaises(FileExistsError):
            write_passport(path, self.record)


if __name__ == "__main__":
    unittest.main()
