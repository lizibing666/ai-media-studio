"""Unit tests for PR pipeline helpers."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "rnd" / "lib"))
import pr_pipeline as pp  # noqa: E402


class PrPipeline(unittest.TestCase):
    def test_parse_pr_url(self):
        text = "https://github.com/o/r/pull/42\n"
        num, url = pp.parse_pr_url(text)
        self.assertEqual(num, 42)
        self.assertIn("/pull/42", url)

    def test_ensure_task_marker(self):
        t, b = pp.ensure_task_marker("RND-9", "title", "body")
        self.assertIn("RND-9", t)
        self.assertIn("RND-9", b)

    def test_analyze_ci_empty(self):
        self.assertFalse(pp.analyze_ci([])["ok"])

    def test_analyze_ci_success(self):
        checks = [
            {"name": "rnd", "conclusion": "SUCCESS", "status": "COMPLETED"},
            {"name": "backend", "conclusion": "SUCCESS", "status": "COMPLETED"},
            {"name": "frontend", "conclusion": "SUCCESS", "status": "COMPLETED"},
        ]
        self.assertTrue(pp.analyze_ci(checks)["ok"])

    def test_analyze_ci_missing(self):
        self.assertEqual(pp.analyze_ci([{"name": "rnd", "conclusion": "SUCCESS"}])["reason"], "missing:backend")

    def test_analyze_ci_duplicate_name_failure(self):
        checks = [
            {"name": "rnd", "conclusion": "SUCCESS"},
            {"name": "backend", "conclusion": "FAILURE"},
            {"name": "backend", "conclusion": "SUCCESS"},
            {"name": "frontend", "conclusion": "SUCCESS"},
        ]
        self.assertEqual(pp.analyze_ci(checks)["reason"], "failed:backend")


if __name__ == "__main__":
    unittest.main()