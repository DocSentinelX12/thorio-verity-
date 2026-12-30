import tempfile
import unittest
from pathlib import Path

from verity_engine.evidence_store import EvidenceStore
from verity_engine.execution import execute_and_record


class ExecutionTests(unittest.TestCase):
    def test_run_is_saved_and_raw_response_is_only_in_ephemeral_result(self):
        scenario = {
            "id": "agency-refund-001",
            "input": "Can I get a refund?",
            "checks": [{"type": "contains", "value": "refund"}],
        }
        with tempfile.TemporaryDirectory() as directory:
            store = EvidenceStore(Path(directory) / "evidence.sqlite3")
            output = execute_and_record(
                scenario, lambda prompt: "I can help with a refund.", store
            )
            self.assertTrue(output["result"]["passed"])
            self.assertEqual(output["evidence"]["scenario_id"], "agency-refund-001")
            self.assertIsNotNone(store.get_run(output["evidence"]["run_id"]))
            self.assertNotIn("response", output["evidence"]["result"])


if __name__ == "__main__":
    unittest.main()
