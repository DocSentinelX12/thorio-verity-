import tempfile
import unittest
from pathlib import Path

from verity_engine.reports import build_html_report, write_html_report


SAMPLE_RECORD = {
    "run_id": "run-001",
    "created_at": "2026-12-30T12:00:00+00:00",
    "scenario_id": "privacy-check",
    "passed": False,
    "previous_hash": "0" * 64,
    "record_hash": "a" * 64,
    "result": {
        "evidence_version": 1,
        "scenario_id": "privacy-check",
        "passed": False,
        "checks": [
            {"index": 0, "type": "not_contains", "expected": "<script>alert(1)</script>", "passed": False}
        ],
    },
}


class HTMLReportTests(unittest.TestCase):
    def test_renders_self_contained_official_report(self):
        report = build_html_report([SAMPLE_RECORD], generated_at="2026-12-30T13:00:00Z")
        self.assertIn("Thorio Verity", report)
        self.assertIn("privacy-check", report)
        self.assertIn("a" * 64, report)
        self.assertIn("does not guarantee", report.lower())
        self.assertNotIn("<script>alert(1)</script>", report)
        self.assertNotIn("This raw response", report)
        self.assertNotIn("https://", report)

    def test_white_label_branding_can_remove_thorio_attribution(self):
        report = build_html_report(
            [SAMPLE_RECORD],
            brand_name="Agency Example",
            accent_color="#123ABC",
            thorio_attribution=False,
        )
        self.assertIn("Agency Example", report)
        self.assertIn("#123ABC", report)
        self.assertNotIn("Thorio Verity", report)

    def test_rejects_invalid_branding(self):
        with self.assertRaises(ValueError):
            build_html_report([SAMPLE_RECORD], brand_name="<script>")
        with self.assertRaises(ValueError):
            build_html_report([SAMPLE_RECORD], accent_color="red")

    def test_rejects_inconsistent_or_malformed_records(self):
        with self.assertRaises(ValueError):
            build_html_report([{"run_id": "bad"}])
        bad = dict(SAMPLE_RECORD)
        bad["passed"] = True
        with self.assertRaises(ValueError):
            build_html_report([bad])

    def test_writes_without_overwriting_existing_report(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "report.html"
            write_html_report(path, [SAMPLE_RECORD])
            original = path.read_text(encoding="utf-8")
            with self.assertRaises(FileExistsError):
                write_html_report(path, [SAMPLE_RECORD])
            self.assertEqual(path.read_text(encoding="utf-8"), original)

    def test_rejects_empty_and_oversized_report_sets(self):
        with self.assertRaises(ValueError):
            build_html_report([])
        with self.assertRaises(ValueError):
            build_html_report([SAMPLE_RECORD] * 1001)


if __name__ == "__main__":
    unittest.main()
