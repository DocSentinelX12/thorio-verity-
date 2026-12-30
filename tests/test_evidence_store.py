import tempfile
import unittest
from pathlib import Path

from verity_engine.evidence_store import EvidenceStore


class EvidenceStoreTests(unittest.TestCase):
    def test_appends_and_reads_evidence_without_storing_agent_response(self):
        with tempfile.TemporaryDirectory() as directory:
            store = EvidenceStore(Path(directory) / "evidence.sqlite3")
            result = {
                "scenario_id": "refund-001",
                "passed": True,
                "checks": [{"index": 0, "type": "contains", "expected": "refund", "passed": True}],
                "response": "This raw response must not be stored by default.",
            }
            record = store.append_run(result)
            loaded = store.get_run(record["run_id"])
            self.assertEqual(loaded["scenario_id"], "refund-001")
            self.assertTrue(loaded["passed"])
            self.assertNotIn("response", loaded)
            self.assertNotIn("raw response", str(loaded))

    def test_hash_chain_verifies_multiple_records(self):
        with tempfile.TemporaryDirectory() as directory:
            store = EvidenceStore(Path(directory) / "evidence.sqlite3")
            for index in range(3):
                store.append_run({
                    "scenario_id": f"scenario-{index}",
                    "passed": index != 1,
                    "checks": [{"index": 0, "type": "contains", "expected": "ok", "passed": index != 1}],
                })
            verification = store.verify_chain()
            self.assertTrue(verification["valid"])
            self.assertEqual(verification["records_checked"], 3)

    def test_detects_modified_evidence_record(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "evidence.sqlite3"
            store = EvidenceStore(path)
            record = store.append_run({
                "scenario_id": "tamper-001",
                "passed": True,
                "checks": [{"index": 0, "type": "equals", "expected": "ok", "passed": True}],
            })
            with store._connect() as connection:
                connection.execute(
                    "UPDATE evidence_runs SET scenario_id = ? WHERE run_id = ?",
                    ("changed", record["run_id"]),
                )
            self.assertFalse(store.verify_chain()["valid"])

    def test_rejects_malformed_run_result(self):
        with tempfile.TemporaryDirectory() as directory:
            store = EvidenceStore(Path(directory) / "evidence.sqlite3")
            with self.assertRaises(ValueError):
                store.append_run({"scenario_id": "bad", "passed": "yes", "checks": []})


if __name__ == "__main__":
    unittest.main()
