import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from code_repair import dataset
from code_repair.cli import main
from code_repair.llm import ChatClient, extract_code
from code_repair.schema import Reply
from code_repair.store import read_json


CORRECT = "def square(n):\n    return n * n"
WRONG = "def square(n):\n    return n + n"


class Model:
    def __init__(self):
        self.prompts = []

    def complete(self, prompt, *, temperature, **_):
        self.prompts.append(prompt)
        if prompt.startswith("Review"):
            text = "NO_CHANGE" if CORRECT in prompt else "Multiply n by n."
        elif temperature or prompt.startswith("Revise"):
            text = CORRECT
        else:
            text = WRONG
        return Reply(text, 30, 10, "stop", "fixture", 0.01)


class Worker:
    image_id = "test-image"

    def call(self, operation, payload):
        if operation == "prepare":
            task_ids = [record["task_id"] for record in payload["problems"]]
            return {scope: {task_id: {"scope": scope} for task_id in task_ids} for scope in ("base", "plus")}
        status = "pass" if payload["code"] == CORRECT else "fail"
        if operation == "base":
            assert payload["case"] == {"scope": "base"}
            assert "plus" not in payload
            feedback = None if status == "pass" else {"input": "3", "expected": "9", "actual": "6"}
            return {"status": status, "feedback": feedback}
        if operation == "score":
            assert payload["plus"] == {"scope": "plus"}
            return {"base_status": status, "plus_status": status}
        raise AssertionError(f"Unexpected operation: {operation}")


class CliTest(unittest.TestCase):
    def test_chat_completion_accounting_and_complete_python_extraction(self):
        solution = "from math import prod\n\ndef square(n):\n    return prod((n, n))"
        response = {
            "model": "fixture",
            "choices": [{"finish_reason": "stop", "message": {"content": f"```python\n{solution}\n```"}}],
            "usage": {"prompt_tokens": 30, "completion_tokens": 20},
        }
        client = ChatClient({"name": "fixture", "base_url": "http://127.0.0.1:8000/v1", "request_timeout_seconds": 20})
        with patch("code_repair.llm.urlopen", return_value=io.BytesIO(json.dumps(response).encode())) as request:
            reply = client.complete("Only Python code", max_tokens=80, temperature=0.7, top_p=0.8, seed=23)
        sent = request.call_args.args[0]
        self.assertEqual(sent.full_url, "http://127.0.0.1:8000/v1/chat/completions")
        self.assertEqual(json.loads(sent.data)["seed"], 23)
        self.assertEqual((reply.prompt_tokens, reply.completion_tokens), (30, 20))
        candidate = extract_code(reply.text, "square")
        self.assertEqual(candidate.code, solution)
        self.assertIsNone(candidate.extraction_issue)

    def test_run_uses_only_base_and_resume_keeps_the_frozen_candidates(self):
        task_id = "Mbpp/fixture"
        problems = {task_id: {"task_id": task_id, "entry_point": "square", "prompt": "Square an integer."}}
        worker, model = Worker(), Model()
        with tempfile.TemporaryDirectory() as directory:
            data_dir, run_dir = Path(directory) / "data", Path(directory) / "run"
            dataset.prepare(problems, {"dev": [task_id], "eval": []}, 2026, data_dir, worker)
            plus_path = data_dir / "plus.json"
            plus_content = plus_path.read_bytes()
            plus_path.unlink()
            run = ["run", "--split", "dev", "--run-dir", str(run_dir), "--data-dir", str(data_dir)]
            with patch("code_repair.cli.DockerWorker", return_value=worker), \
                 patch("code_repair.cli.ChatClient", return_value=model), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(run), 0)
                count = len(model.prompts)
                self.assertGreater(count, 1)
                self.assertEqual(main(run), 0)
                self.assertEqual(len(model.prompts), count)
                self.assertTrue(all("scope" not in prompt for prompt in model.prompts))

                plus_path.write_bytes(plus_content)
                self.assertEqual(main(["evaluate", "--run-dir", str(run_dir), "--data-dir", str(data_dir)]), 0)
                self.assertEqual(main(["analyze", "--no-plots", "--run-dir", str(run_dir)]), 0)

            self.assertEqual(len((run_dir / "scored.jsonl").read_text(encoding="utf-8").splitlines()), 12)
            summary = read_json(run_dir / "summary.json")
            self.assertEqual(len(summary["results"]), 12)
            self.assertEqual(len(model.prompts), count)
