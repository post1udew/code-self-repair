"""MBPP+ (EvalPlus v0.2.0) protocol with the six unified methods.

Same generation protocol as reproduce.py (six methods, ten debug turns, one
public assertion visible, 8192 output tokens). The only change is the task
source and the oracle: the prompt is the MBPP+ prompt (docstring plus the
first assertion), the public check runs the single input that the prompt
shows, and the final score runs every MBPP+ input (base and plus).
"""
import argparse
import gzip
import json
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

from code_repair import self_refine
from code_repair.cli import freeze_manifest
from code_repair.dataset import load_bundle, load_manifest
from code_repair.llm import CODE_BLOCK, ChatClient
from code_repair.public_runner import DockerWorker
from code_repair.store import RunStore, read_json, write_json, write_jsonl

METHODS = ("direct", "resample", "refine", "simple", "unit", "explain")
TURNS = 10
REFINEMENTS = self_refine.ATTEMPTS - 1
# Mbpp/255 carries a 3.29 GB plus payload (the other 223 tasks total 20 MB) and
# its reference solution is killed by the cgroup memory limit while scoring.
EXCLUDED = frozenset({255})


def protocol_digest():
    digest = sha256()
    for filename in (__file__, self_refine.__file__):
        digest.update(Path(filename).read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def prompt_assertions(prompt):
    return [line.strip() for line in prompt.splitlines() if line.strip().startswith("assert")]


def public_index(problem):
    """Which base_input the prompt assertion refers to.

    223 of 224 tasks show base_input[0]; task 162 shows base_input[1].
    """
    shown = prompt_assertions(problem["prompt"])
    listed = prompt_assertions(problem["assertion"])
    if not shown:
        return 0
    for index, line in enumerate(listed):
        if line == shown[0]:
            return index
    squash = lambda text: re.sub(r"\s+", "", text)
    for index, line in enumerate(listed):
        if squash(line) == squash(shown[0]):
            return index
    return 0


def initial_messages(task):
    return [
        {"role": "system", "content": "You are a Python programming expert. When solving or revising, "
         "respond only with a complete Python program in one Python code block. Omit test calls and examples. "
         "For requested reviews or explanations, give concise prose."},
        {"role": "user", "content": f"Solve this Python task:\n{task['prompt']}"},
    ]


def final_answer(reply, thinking):
    if not thinking:
        return reply.text
    _, separator, answer = reply.text.rpartition("</think>")
    if not separator and reply.finish_reason != "length":
        raise ValueError("Missing Thinking delimiter. Check the server chat template.")
    return answer.strip() if separator else ""


def code_from(reply):
    blocks = CODE_BLOCK.findall(reply)
    return (blocks[0] if blocks else reply).strip()


def trajectory(method, messages, initial, ask, check, test_line, *, legacy_feedback=False, archived_refine=False):
    """Only the public oracle is accessible during generation."""
    history = [*messages, {"role": "assistant", "content": initial}]
    current = code_from(initial)
    if method == "direct":
        return current
    if method == "resample":
        for turn in range(1, 3):
            if check(current)["status"] == "pass":
                break
            current = code_from(ask(messages, turn, "sample", 0.7))
        return current

    def follow(instruction, turn, phase, temperature=0.0):
        history.append({"role": "user", "content": instruction})
        reply = ask(list(history), turn, phase, temperature)
        history.append({"role": "assistant", "content": reply})
        return reply

    if method == "refine":
        if not archived_refine:
            return self_refine.refine(messages, initial, current, ask).code
        for turn in range(1, 4):
            follow("Review correctness. Locate a specific defect, give a counterexample and suggest "
                   "an actionable correction. State when the solution already meets the task.",
                   turn, "feedback", 0.7)
            current = code_from(follow("Use the feedback to improve the solution. Preserve correct behavior. "
                                       "Respond with the complete Python code.", turn, "revise", 0.7))
        return current

    for turn in range(1, TURNS + 1):
        result = check(current)
        passed = result["status"] == "pass"
        if method == "explain":
            follow("Describe what each line of the current Python program does.", turn, "explain")
        if passed:
            request = "Check this solution again. Correct any remaining errors and return the Python solution."
        elif method == "simple":
            request = "The solution is incorrect. Supply corrected Python code."
        else:
            details = json.dumps(result["feedback"] or result["status"], ensure_ascii=False)
            stage = (result["feedback"] or {}).get("stage")
            if not legacy_feedback and stage == "module_load":
                request = f"Loading the program or test setup failed before the test ran.\n{details}\nReturn corrected Python code."
            else:
                request = f"The supplied test failed.\n{test_line}\n{details}\nReturn corrected Python code."
        candidate = code_from(follow(request, turn, "verify" if passed else "repair"))
        if passed:
            return candidate if check(candidate)["status"] == "pass" else current
        current = candidate
    return current


def assess(store, worker, task, code, *, public, base_cases, plus_cases):
    kind = "public" if public else "full"
    identity = (task["task_id"], sha256(code.encode()).hexdigest())
    cached = store.get(kind, *identity)
    if cached is not None:
        return cached
    base = base_cases[task["key"]]
    if public:
        index = task["public_index"]
        scope = {**base, "inputs": base["inputs"][index:index + 1],
                 "expected": base["expected"][index:index + 1], "ref_time": base["ref_time"][index:index + 1]}
        result = worker.call("base", {"task_id": task["key"], "case": scope, "code": code})
        if result["status"] not in ("pass", "fail", "timeout"):
            raise ValueError("Invalid execution result")
    else:
        result = worker.call("score", {"task_id": task["key"], "code": code,
                                       "base": base, "plus": plus_cases[task["key"]]})
        base_status, plus_status = result["base_status"], result["plus_status"]
        status = ("pass" if base_status == "pass" and plus_status == "pass"
                  else "timeout" if "timeout" in (base_status, plus_status) else "fail")
        result = {"status": status, "base_status": base_status, "plus_status": plus_status}
    store.put(kind, identity, result)
    return result


def run_task(task, store, worker, client, model, seed, base_cases, plus_cases):
    key = task["task_id"]
    messages = initial_messages(task)

    def ask(history, turn, phase, temperature):
        identity = (key, method, turn, phase)
        saved = store.get("calls", *identity)
        if saved:
            if saved["messages"] != history:
                raise ValueError("Changed conversation on resume")
            return saved["text"]
        params = dict(max_tokens=model["code_tokens"], temperature=temperature,
                      top_p=1.0, seed=seed + key * 100 + turn)
        reply = client.complete(history, **params)
        if reply.model != model["name"]:
            raise ValueError("Unexpected model served")
        answer = final_answer(reply, model.get("thinking", False))
        record = asdict(reply)
        record["text"] = answer
        record["missing_answer"] = not answer
        store.put("calls", identity, dict(task_id=key, method=method, turn=turn, phase=phase,
                                         messages=history, **params, **record))
        if reply.finish_reason == "length":
            print(f"Output limit: {identity}", flush=True)
        return answer

    method = "direct"
    initial = ask(messages, 0, "generate", 0.0)
    for method in METHODS:
        if store.get("final", key, method) is None:
            code = trajectory(method, messages, initial, ask,
                              lambda candidate: assess(store, worker, task, candidate, public=True,
                                                       base_cases=base_cases, plus_cases=plus_cases),
                              task["test_line"])
            store.put("final", (key, method), dict(task_id=key, method=method, code=code))


def generate_all(store, tasks, ids, worker, client, config, base_cases, plus_cases):
    def generate(key):
        task = tasks[key]
        local = RunStore(store.path)
        with closing(sqlite3.connect(store.path / "run.sqlite3", timeout=90)) as local.db:
            run_task(task, local, worker, client, config["model"], config["seed"], base_cases, plus_cases)
        return key

    with ThreadPoolExecutor(max_workers=config.get("parallel_tasks", 1)) as pool:
        jobs = [pool.submit(generate, key) for key in ids]
        try:
            for i, job in enumerate(as_completed(jobs), 1):
                print(f"Frozen MBPP+ {job.result()} ({i}/{len(ids)})", flush=True)
        finally:
            for job in jobs:
                job.cancel()


def load_tasks(prepared_dir, dataset_file, limit=None):
    prepared = load_manifest(prepared_dir)
    meta = load_bundle(prepared_dir, prepared, "tasks")
    raw = dataset_file.read_bytes()
    if sha256(raw).hexdigest() != prepared["dataset_sha256"]:
        raise ValueError("Unexpected MBPP+ archive checksum")
    problems = {}
    for line in gzip.decompress(raw).decode("utf-8").splitlines():
        if line.strip():
            problem = json.loads(line)
            problems[problem["task_id"]] = problem
    keys = sorted((key for key in meta if 11 <= int(key.split("/")[1]) <= 510),
                  key=lambda key: int(key.split("/")[1]))
    keys = [key for key in keys if int(key.split("/")[1]) not in EXCLUDED]
    if limit is not None:
        keys = keys[:limit]
    tasks = []
    for key in keys:
        problem = problems[key]
        shown = prompt_assertions(problem["prompt"])
        tasks.append({
            "task_id": int(key.split("/")[1]), "key": key,
            "prompt": problem["prompt"], "entry_point": problem["entry_point"],
            "test_line": shown[0] if shown else "",
            "public_index": public_index(problem),
            "canonical_solution": problem["canonical_solution"],
        })
    return prepared, tasks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared-dir", type=Path, required=True)
    parser.add_argument("--dataset-file", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    config = read_json(args.config)
    prepared, tasks = load_tasks(args.prepared_dir, args.dataset_file, args.limit)
    base_cases = load_bundle(args.prepared_dir, prepared, "base")
    plus_cases = load_bundle(args.prepared_dir, prepared, "plus")
    worker = DockerWorker(config["sandbox"])
    client = ChatClient(config["model"])
    tasks_by_key = {task["task_id"]: task for task in tasks}
    ids = [task["task_id"] for task in tasks]
    with RunStore(args.run_dir) as store:
        manifest = {
            "config": config, "image_id": worker.image_id, "task_ids": ids, "methods": list(METHODS),
            "dataset_sha256": prepared["dataset_sha256"], "prepared": prepared,
            "protocol_sha256": protocol_digest(),
            "split": "mbppplus-test", "excluded": sorted(EXCLUDED), "debug_turns": TURNS,
            "refine_rounds": REFINEMENTS,
            "refine_version": self_refine.VERSION, "refine_attempts": self_refine.ATTEMPTS,
            "public_index": {str(task["task_id"]): task["public_index"] for task in tasks},
        }
        freeze_manifest(store, manifest)
        for task in tasks:
            code = task["canonical_solution"]
            result = assess(store, worker, task, code, public=False,
                            base_cases=base_cases, plus_cases=plus_cases)
            if result["status"] != "pass":
                raise ValueError(f"Reference failed on MBPP+ {task['key']}: {result}")
        print(f"Reference passed for {len(tasks)} tasks.", flush=True)
        generate_all(store, tasks_by_key, ids, worker, client, config, base_cases, plus_cases)
        write_jsonl(store.path / "calls.jsonl", store.records("calls"))
        counts = dict.fromkeys(METHODS, 0)
        for row in store.records("final"):
            task = tasks_by_key[row["task_id"]]
            result = assess(store, worker, task, row["code"], public=False,
                            base_cases=base_cases, plus_cases=plus_cases)
            counts[row["method"]] += result["status"] == "pass"
            identity = (row["task_id"], row["method"])
            if store.get("scored", *identity) is None:
                store.put("scored", identity, {**row, **result})
        write_jsonl(store.path / "scored.jsonl", store.records("scored"))
        if len(list(store.records("scored"))) != len(ids) * len(METHODS):
            raise ValueError("Incomplete score grid")
        write_json(store.path / "summary.json", {"n": len(ids), "passes": counts})


if __name__ == "__main__":
    main()
