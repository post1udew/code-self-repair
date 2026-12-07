from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass
from hashlib import sha256
from string import Template
from time import monotonic

from code_repair.llm import ChatClient, extract_code
from code_repair.public_runner import DockerWorker
from code_repair.schema import METHODS, ROUNDS, Candidate, Task
from code_repair.store import RunStore, json_text


@dataclass
class RoundResult:
    candidate: Candidate
    carry_forward: bool = False
    base_status: str | None = None
    base_checks: int = 0
    stop_reason: str | None = None
    feedback: str | None = None

    def record(self, task_id: str, method: str, round_number: int) -> dict:
        return {
            "task_id": task_id,
            "method": method,
            "round": round_number,
            "code": self.candidate.code,
            "code_sha256": self.candidate.digest,
            "extraction_issue": self.candidate.extraction_issue,
            "carry_forward": self.carry_forward,
            "base_status": self.base_status,
            "base_checks": self.base_checks,
            "stop_reason": self.stop_reason,
            "feedback": self.feedback,
        }


class _Experiment:
    def __init__(self, store, settings, prompts, client, worker, base_cases):
        self.store = store
        self.settings = settings
        self.prompts = {name: Template(value) for name, value in prompts.items()}
        self.client = client
        self.worker = worker
        self.base_cases = base_cases

    def complete(self, task, method, round_number, phase, **arguments) -> str:
        key = (task.task_id, method, round_number, phase)
        saved = self.store.get("calls", *key)
        if saved is not None:
            return saved["text"]

        prompt = self.prompts[phase].substitute(
            problem=task.prompt, entry_point=task.entry_point, **arguments
        )
        seed = self.settings["seed"]
        temperature, top_p = 0.0, 1.0
        if method == "B1":
            task_seed = sha256(json_text([seed, task.task_id]).encode("utf-8")).digest()
            seed = (int.from_bytes(task_seed[:4], "big") + round_number) % (2**31)
            temperature = self.settings["sampling_temperature"]
            top_p = self.settings["sampling_top_p"]

        params = {
            "max_tokens": self.settings["review_tokens" if phase == "review" else "code_tokens"],
            "temperature": temperature,
            "top_p": top_p,
            "seed": seed,
        }
        reply = self.client.complete(prompt, **params)
        self.store.put("calls", key, {
            **asdict(reply), **params, "prompt": prompt,
            "task_id": task.task_id, "method": method, "round": round_number, "phase": phase,
        })
        return reply.text

    def base(self, task: Task, candidate: Candidate) -> dict:
        key = (task.task_id, candidate.digest)
        saved = self.store.get("base_checks", *key)
        if saved is not None:
            return saved

        started = monotonic()
        result = self.worker.call("base", {
            "task_id": task.task_id,
            "case": self.base_cases[task.task_id],
            "code": candidate.code,
        })
        if result.get("status") not in {"pass", "fail", "timeout"}:
            raise RuntimeError(f"Unexpected base check status for {task.task_id}.")
        record = {
            **result, "task_id": task.task_id, "code_sha256": candidate.digest,
            "elapsed_seconds": monotonic() - started,
        }
        self.store.put("base_checks", key, record)
        return record

    def next_round(self, task: Task, method: str, round_number: int, previous: dict) -> RoundResult:
        candidate = Candidate(previous["code"], previous["extraction_issue"])
        status = previous["base_status"]
        stop_reason = previous["stop_reason"]
        if method == "B0" or stop_reason is not None:
            return RoundResult(candidate, carry_forward=True, base_status=status, stop_reason=stop_reason)

        if method == "M1":
            feedback = self.complete(task, method, round_number, "review", code=candidate.code).strip()
            if feedback == "NO_CHANGE":
                return RoundResult(candidate, stop_reason="no_change", feedback=feedback)
            repaired = self.complete(task, method, round_number, "repair", code=candidate.code, feedback=feedback)
            return RoundResult(extract_code(repaired, task.entry_point), feedback=feedback)

        # The preceding round already checked its selected candidate. Loading its
        # result from the cache also gives M2 the corresponding failure feedback.
        checked = self.base(task, candidate)
        status = checked["status"]
        checks = int(previous["base_status"] is None)
        if status == "pass":
            return RoundResult(candidate, base_status=status, base_checks=checks, stop_reason="base_pass")

        feedback = None
        if method == "B1":
            replacement = self.complete(task, method, round_number, "generate")
        else:
            details = checked.get("feedback")
            feedback = json_text(details) if details is not None else f"Base test status: {status}"
            replacement = self.complete(
                task, method, round_number, "repair", code=candidate.code, feedback=feedback
            )

        revised = extract_code(replacement, task.entry_point)
        if revised.code != candidate.code:
            status = self.base(task, revised)["status"]
            checks += 1
        return RoundResult(
            revised, base_status=status, base_checks=checks,
            stop_reason="base_pass" if status == "pass" else None, feedback=feedback,
        )


def run_experiment(
    store: RunStore,
    tasks: Iterable[Task],
    *,
    settings: dict,
    prompts: Mapping[str, str],
    client: ChatClient,
    worker: DockerWorker,
    base_cases: Mapping[str, dict],
    progress: Callable[[str], None] | None = None,
) -> None:
    """Run or resume a paired experiment with a shared initial candidate."""
    tasks = tuple(tasks)
    experiment = _Experiment(store, settings, prompts, client, worker, base_cases)
    if progress is not None:
        progress(f"Generating or loading initial candidates for {len(tasks)} tasks")
    for task in tasks:
        key = (task.task_id, "B0", 0)
        if store.get("rounds", *key) is None:
            text = experiment.complete(task, "B0", 0, "generate")
            initial = RoundResult(extract_code(text, task.entry_point))
            store.put("rounds", key, initial.record(*key))

    for method in METHODS:
        if progress is not None:
            progress(f"Running or loading {method} results for {len(tasks)} tasks")
        for task in tasks:
            initial = store.get("rounds", task.task_id, "B0", 0)
            if method != "B0" and store.get("rounds", task.task_id, method, 0) is None:
                store.put("rounds", (task.task_id, method, 0), {**initial, "method": method})
            previous = initial
            for round_number in range(1, ROUNDS + 1):
                key = (task.task_id, method, round_number)
                current = store.get("rounds", *key)
                if current is None:
                    current = experiment.next_round(task, method, round_number, previous).record(*key)
                    store.put("rounds", key, current)
                previous = current
