import csv
import unittest
from pathlib import Path

from code_repair.final_report import IDS, METHODS, outcome


class FinalReportTests(unittest.TestCase):
    def test_failure_stage(self):
        failure = {"status": "fail", "feedback": {"exception": "AssertionError()"}}
        self.assertEqual(outcome(" ", failure), "empty")
        self.assertEqual(outcome("def f(): pass", failure), "test_AssertionError")
        failure["feedback"]["stage"] = "module_load"
        self.assertEqual(outcome("assert False", failure), "load_AssertionError")
        self.assertEqual(outcome("pass", {"status": "timeout"}), "timeout")

    def test_published_pairs_match_report(self):
        root = Path(__file__).resolve().parents[1]
        with (root / "results/final.csv").open(encoding="utf8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        report = (root / "FINAL_RESULTS.md").read_text(encoding="utf8")
        self.assertEqual(len(rows), 2 * len(IDS))
        for model in ("instruct", "thinking"):
            group = [r for r in rows if r["model"] == model]
            self.assertEqual({int(r["task_id"]) for r in group}, IDS)
            for row in group:
                self.assertEqual(row["verify_text_differs"] != "", row["initial_public"] == "pass")
            for method in METHODS:
                n = sum(r[method] == "pass" for r in group)
                fixed = sum(r[method] == "pass" and r["direct"] != "pass" for r in group)
                broken = sum(r[method] != "pass" and r["direct"] == "pass" for r in group)
                self.assertIn(f"| {model} | {method} | {n} | {n/len(IDS):.1%} | {fixed} | {broken} |", report)
