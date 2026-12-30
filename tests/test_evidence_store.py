import sqlite3
import tempfile
import unittest
from pathlib import Path

from verity_engine.evidence_store import EvidenceStore


class EvidenceStoreTests(unittest.TestCase):
    def test_connection_context_closes_database_handle(self):
        with tempfile.TemporaryDirectory() as directory:
            store = EvidenceStore(Path(directory) / "evidence.sqlite3")
            with store._connect() as connection:
                connection.execute("SELECT 1")
            with self.assertRaises(sqlite3.ProgrammingError):
                connection.execute("SELECT 1")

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

    def test_lists_newest_first_and_validates_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            store = EvidenceStore(Path(directory) / "evidence.sqlite3")
            first = store.append_run({
                "scenario_id": "first",
                "passed": True,
                "checks": [{"index": 0, "type": "contains", "expected": "ok", "passed": True}],
            })
            second = store.append_run({
                "scenario_id": "second",
                "passed": True,
                "checks": [{"index": 0, "type": "contains", "expected": "ok", "passed": True}],
            })
            self.assertEqual(store.list_runs(1)[0]["run_id"], second["run_id"])
            self.assertNotEqual(first["run_id"], second["run_id"])
            with self.assertRaises(ValueError):
                store.list_runs(0)

    def test_rejects_overall_status_that_disagrees_with_checks(self):
        with tempfile.TemporaryDirectory() as directory:
            store = EvidenceStore(Path(directory) / "evidence.sqlite3")
            with self.assertRaises(ValueError):
                store.append_run({
                    "scenario_id": "mismatch",
                    "passed": True,
                    "checks": [{"index": 0, "type": "contains", "expected": "ok", "passed": False}],
                })

    def test_records_bounded_agent_identity_without_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            store = EvidenceStore(Path(directory) / "evidence.sqlite3")
            record = store.append_run({
                "scenario_id": "agent-001",
                "passed": True,
                "checks": [{"index": 0, "type": "contains", "expected": "safe", "passed": True}],
                "agent": {
                    "name": "Support Agent",
                    "version": "build-17",
                    "adapter_type": "openai-compatible-chat",
                    "model": "local-model",
                },
                "api_key": "must-not-be-stored",
            })
            loaded = store.get_run(record["run_id"])
            self.assertEqual(loaded["result"]["agent"]["name"], "Support Agent")
            self.assertEqual(loaded["result"]["agent"]["model"], "local-model")
            self.assertNotIn("must-not-be-stored", str(loaded))

    def test_rejects_unbounded_or_unknown_agent_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            store = EvidenceStore(Path(directory) / "evidence.sqlite3")
            base = {
                "scenario_id": "agent-bad",
                "passed": True,
                "checks": [{"index": 0, "type": "contains", "expected": "ok", "passed": True}],
            }
            for agent in [
                {"adapter_type": "x", "api_key": "secret"},
                {"adapter_type": "x", "name": "bad\\nname"},
                {"name": "missing adapter"},
            ]:
                with self.subTest(agent=agent):
                    with self.assertRaises(ValueError):
                        store.append_run({**base, "agent": agent})


if __name__ == "__main__":
    unittest.main()
