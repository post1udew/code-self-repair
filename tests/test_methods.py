from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

from code_repair.methods import run_experiment
from code_repair.schema import METHODS, Reply, Task
from code_repair.store import RunStore


SETTINGS = {
    "seed": 7107,
    "review_tokens": 256,
    "code_tokens": 768,
    "sampling_temperature": 0.7,
    "sampling_top_p": 0.8,
}
PROMPTS = {
    "generate": "Generate $entry_point for $problem",
    "review": "Review $entry_point for $problem: $code",
    "repair": "Repair $entry_point for $problem: $code\n$feedback",
}
ORIGINAL = "def f(): return 0"
INVALID = "def f(): return ("
PASSING = "def f(): return 1"


def reply(text):
    return Reply(text, 15, 10, "stop", "fake-model", 0.01)


def base_result(operation, payload):
    assert operation == "base"
    assert payload["case"] == {"public": True}
    if payload["code"] == PASSING:
        return {"status": "pass", "feedback": None}
    return {"status": "fail", "feedback": {"expected": 1, "actual": 0}}


class ExperimentTests(TestCase):
    def test_paired_methods_and_cached_base_checks(self):
        tasks = [Task("task-1", "first problem", "f"), Task("task-2", "second problem", "f")]
        client = Mock()
        client.complete.side_effect = map(reply, [
            ORIGINAL, PASSING, INVALID, PASSING, "NO_CHANGE with an explanation", INVALID,
            " NO_CHANGE \n", "NO_CHANGE", PASSING,
        ])
        worker = Mock()
        worker.call.side_effect = base_result

        with TemporaryDirectory() as directory, RunStore(Path(directory)) as store:
            run_experiment(
                store, tasks, settings=SETTINGS, prompts=PROMPTS, client=client, worker=worker,
                base_cases={task.task_id: {"public": True} for task in tasks},
            )

            prompts = [call.args[0] for call in client.complete.call_args_list]
            self.assertEqual(prompts[:4], [
                "Generate f for first problem", "Generate f for second problem",
                "Generate f for first problem", "Generate f for first problem",
            ])
            samples = [store.get("calls", "task-1", "B1", number, "generate") for number in (1, 2)]
            self.assertNotEqual(samples[0]["seed"], samples[1]["seed"])
            self.assertEqual([(row["temperature"], row["top_p"]) for row in samples], [(0.7, 0.8)] * 2)

            for method in METHODS:
                initial = store.get("rounds", "task-1", method, 0)
                self.assertEqual(initial["code"], ORIGINAL)
                self.assertFalse(initial["carry_forward"])
            self.assertEqual(len(list(store.records("rounds"))), 24)
            self.assertTrue(store.get("rounds", "task-1", "B0", 2)["carry_forward"])

            sampled = store.get("rounds", "task-1", "B1", 1)
            self.assertEqual((sampled["code"], sampled["base_status"], sampled["base_checks"]), (INVALID, "fail", 2))
            self.assertIsNotNone(sampled["extraction_issue"])
            self.assertEqual(store.get("rounds", "task-1", "B1", 2)["base_checks"], 1)
            self.assertEqual(store.get("rounds", "task-1", "B1", 2)["code"], PASSING)

            reviewed = store.get("rounds", "task-1", "M1", 2)
            self.assertEqual((reviewed["code"], reviewed["base_checks"], reviewed["stop_reason"]), (INVALID, 0, "no_change"))
            repaired = store.get("rounds", "task-1", "M2", 1)
            self.assertEqual((repaired["code"], repaired["base_checks"], repaired["stop_reason"]), (PASSING, 2, "base_pass"))
            self.assertIn('"expected": 1', repaired["feedback"])
            for task_id, method in [("task-1", "M2"), ("task-2", "B1"), ("task-2", "M2")]:
                carried = store.get("rounds", task_id, method, 2)
                self.assertEqual((carried["carry_forward"], carried["base_checks"], carried["base_status"]), (True, 0, "pass"))

            self.assertEqual(worker.call.call_count, 4)
            self.assertEqual(len(list(store.records("base_checks"))), 4)

    def test_resume_reuses_completed_calls_and_checks(self):
        task = Task("task-1", "first problem", "f")
        client = Mock()
        client.complete.side_effect = [reply(ORIGINAL), reply(PASSING), reply("NO_CHANGE"), reply(PASSING)]
        worker = Mock()
        worker.call.side_effect = [
            {"status": "fail", "feedback": {"expected": 1}},
            RuntimeError("worker interrupted"),
            {"status": "pass", "feedback": None},
        ]
        arguments = dict(settings=SETTINGS, prompts=PROMPTS, client=client, worker=worker, base_cases={task.task_id: {}})

        with TemporaryDirectory() as directory:
            with RunStore(Path(directory)) as store:
                with self.assertRaisesRegex(RuntimeError, "worker interrupted"):
                    run_experiment(store, [task], **arguments)
                self.assertIsNotNone(store.get("calls", task.task_id, "B1", 1, "generate"))
                self.assertIsNone(store.get("rounds", task.task_id, "B1", 1))

            with RunStore(Path(directory)) as store:
                run_experiment(store, [task], **arguments)
                self.assertEqual(store.get("rounds", task.task_id, "B1", 1)["base_checks"], 2)
                self.assertEqual(store.get("rounds", task.task_id, "M2", 1)["base_checks"], 2)
                run_experiment(store, [task], **arguments)

        self.assertEqual(client.complete.call_count, 4)
        self.assertEqual(worker.call.call_count, 3)
