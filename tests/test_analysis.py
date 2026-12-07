import json
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path

from code_repair.analyze import analyze_run
from code_repair.evaluate import evaluate_run
from code_repair.schema import METHODS
from code_repair.store import RunStore


class FakeWorker:
    """Return declared synthetic scores; never execute the code string."""

    def __init__(self, fail_after=None):
        self.calls = []
        self.fail_after = fail_after

    def call(self, operation, payload):
        if self.fail_after is not None and len(self.calls) == self.fail_after:
            raise RuntimeError("simulated infrastructure interruption")
        self.calls.append((operation, payload))
        base, plus = payload["code"].split("/")
        return {"base_status": base, "plus_status": plus}


def populate(store, task_ids, *, omit=None):
    for i, task_id in enumerate(task_ids):
        original = "pass/pass" if i % 2 == 0 else "pass/fail"
        for method in METHODS:
            for round_index in range(3):
                key = (task_id, method, round_index)
                if key == omit:
                    continue
                code = original
                if method == "M1" and round_index > 0:
                    code = "pass/fail"  # regress every initially strict pass
                if method == "M2" and round_index > 0:
                    code = "pass/pass"  # fix every initially strict fail
                store.put("rounds", key, {
                    "task_id": task_id, "method": method, "round": round_index,
                    "code": code, "code_sha256": sha256(code.encode()).hexdigest(),
                    "extraction_issue": None, "carry_forward": round_index > 0,
                    "base_status": None, "base_checks": 0, "stop_reason": None, "feedback": None,
                })
        for method, round_index, phase in (("B0", 0, "generate"), ("M1", 1, "review"),
                                           ("M1", 1, "repair"), ("M2", 1, "repair")):
            store.put("calls", (task_id, method, round_index, phase), {
                "task_id": task_id, "method": method, "round": round_index, "phase": phase,
                "prompt_tokens": 10, "completion_tokens": 5, "elapsed_seconds": 0.5,
            })


class AnalysisTests(unittest.TestCase):
    def test_complete_grid_required_before_scoring(self):
        with tempfile.TemporaryDirectory() as temporary, RunStore(Path(temporary)) as store:
            populate(store, ["a"], omit=("a", "M2", 2))
            worker = FakeWorker()
            with self.assertRaisesRegex(ValueError, "Incomplete candidate grid"):
                evaluate_run(store, ["a"], {"a": {}}, {"a": {}}, worker)
            self.assertEqual(worker.calls, [])

    def test_resume_deduplicates_assessments_and_preserves_grid(self):
        with tempfile.TemporaryDirectory() as temporary:
            with RunStore(Path(temporary)) as store:
                populate(store, ["a", "b"])
                worker = FakeWorker(fail_after=1)
                with self.assertRaisesRegex(RuntimeError, "interruption"):
                    evaluate_run(store, ["a", "b"], {"a": {}, "b": {}}, {"a": {}, "b": {}}, worker)
                self.assertEqual(len(list(store.records("assessments"))), 1)
            with RunStore(Path(temporary)) as store:
                worker = FakeWorker()
                rows = evaluate_run(store, ["a", "b"], {"a": {}, "b": {}}, {"a": {}, "b": {}}, worker)
                self.assertEqual(len(worker.calls), 3)  # two distinct hashes for each task, one already done
                self.assertEqual(len(rows), 24)
                evaluate_run(store, ["a", "b"], {"a": {}, "b": {}}, {"a": {}, "b": {}}, worker)
                self.assertEqual(len(worker.calls), 3)
                self.assertEqual(len((Path(temporary) / "scored.jsonl").read_text().splitlines()), 24)

    def test_all_200_tasks_pairing_costs_and_statistics(self):
        with tempfile.TemporaryDirectory() as temporary, RunStore(Path(temporary)) as store:
            task_ids = [str(i) for i in range(200)]
            populate(store, task_ids)
            cases = dict.fromkeys(task_ids, {})
            evaluate_run(store, task_ids, cases, cases, FakeWorker())
            summary = analyze_run(store, task_ids, {"seed": 2026, "replicates": 1000}, plots=False)
            rows = {(row["method"], row["round"]): row for row in summary["results"]}
            self.assertEqual(len(rows), 12)
            m2 = rows["M2", 2]
            self.assertEqual(m2["n_tasks"], 200)
            self.assertEqual(m2["strict_accuracy"], 1)
            self.assertEqual(m2["fix_count"], 100)
            self.assertEqual(m2["fix_rate"], 1)
            self.assertEqual(m2["regression_count"], 0)
            self.assertEqual(m2["net_gain"], 0.5)
            self.assertEqual(rows["M1", 2]["regression_rate"], 1)
            self.assertEqual(rows["B0", 2]["base_only_gap_count"], 100)
            self.assertEqual(rows["B0", 2]["initial_base_pass_plus_fail_count"], 100)
            self.assertEqual(rows["B0", 2]["total_tokens"], 3000)
            self.assertEqual(rows["B0", 2]["incremental_total_tokens"], 0)
            self.assertEqual(rows["M1", 2]["total_tokens"], 9000)
            self.assertEqual(rows["M1", 2]["model_calls"], 600)
            self.assertEqual(rows["M2", 2]["total_tokens"], 6000)
            self.assertEqual(rows["M2", 2]["tokens_per_strict_pass"], 30)
            self.assertIsNone(rows["M1", 2]["tokens_per_strict_pass"])
            self.assertEqual(summary["physical_model_cost"]["total_tokens"], 12000)
            self.assertEqual(summary["physical_offline_scoring"]["checks"], 400)
            self.assertEqual(summary["m2_minus_m1"][2]["difference"], 1)
            self.assertEqual(summary["m2_minus_m1"][2]["ci95"], [1, 1])
            repeated = analyze_run(store, task_ids, {"seed": 2026, "replicates": 1000}, plots=False)
            self.assertEqual(repeated, summary)
            self.assertEqual(json.loads((Path(temporary) / "summary.json").read_text())["n_tasks"], 200)
            self.assertEqual(len((Path(temporary) / "table.csv").read_text().splitlines()), 13)

    def test_zero_denominator_and_missing_score(self):
        with tempfile.TemporaryDirectory() as temporary, RunStore(Path(temporary)) as store:
            populate(store, ["a"])
            with self.assertRaisesRegex(ValueError, "Missing or stale"):
                analyze_run(store, ["a"], {"seed": 1, "replicates": 10}, plots=False)
            evaluate_run(store, ["a"], {"a": {}}, {"a": {}}, FakeWorker())
            result = analyze_run(store, ["a"], {"seed": 1, "replicates": 10}, plots=False)
            self.assertIsNone(result["results"][0]["fix_rate"])


if __name__ == "__main__":
    unittest.main()
