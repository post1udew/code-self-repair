"""Isolated MBPP protocol following Chen et al., Appendix G (chat variants)."""
import argparse
import ast
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

from code_repair import frozen, self_refine
from code_repair.cli import freeze_manifest
from code_repair.llm import CODE_BLOCK, ChatClient
from code_repair.public_runner import DockerWorker
from code_repair.store import RunStore, read_json, write_json, write_jsonl

METHODS = ("direct", "resample", "refine", "simple", "unit", "explain")
TURNS = 10
REFINEMENTS = self_refine.ATTEMPTS - 1


def protocol_digest():
    digest = sha256()
    for filename in (__file__, self_refine.__file__):
        digest.update(Path(filename).read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def assertions(code, scope):
    """Docker child only. Capture the left operand once, without re-evaluating it."""
    namespace = {"__name__": "__main__"}
    try:
        exec(code, namespace)
        exec(scope["setup"], namespace)
    except BaseException as error:
        return {"stage": "module_load", "exception": repr(error)[:500]}
    for test in scope["tests"]:
        tree = ast.parse(test)
        observed = []

        def capture(value):
            observed.append(value)
            return value

        namespace["__mbpp_observe"] = capture
        for node in tree.body:
            if isinstance(node, ast.Assert) and isinstance(node.test, ast.Compare):
                node.test.left = ast.Call(ast.Name("__mbpp_observe", ast.Load()), [node.test.left], [])
        try:
            exec(compile(ast.fix_missing_locations(tree), "<test>", "exec"), namespace)
        except BaseException as error:
            failure = {"test": test, "exception": repr(error)[:500]}
            if observed:
                failure["actual"] = repr(observed[-1])[:500]
            return failure
    return None


def initial_messages(task):
    return [
        {"role": "system", "content": "You are a Python programming expert. When solving or revising, "
         "respond only with a complete Python program in one Python code block. Omit test calls and examples. "
         "For requested reviews or explanations, give concise prose."},
        {"role": "user", "content": f"Solve this Python task:\n{task['text']}\n{task['test_list'][0]}"},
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


def trajectory(method, messages, initial, ask, check, *, legacy_feedback=False, archived_refine=False):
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
        # Replay only. Never generate a new fixed-length trajectory.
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
                request = f"The supplied test failed.\n{messages[1]['content'].splitlines()[-1]}\n{details}\nReturn corrected Python code."
        candidate = code_from(follow(request, turn, "verify" if passed else "repair"))
        if passed:
            return candidate if check(candidate)["status"] == "pass" else current
        current = candidate
    return current


def run_task(task, store, worker, client, model, seed):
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
                              lambda candidate: assess(store, worker, task, candidate, public=True))
            store.put("final", (key, method), dict(task_id=key, method=method, code=code))


def assess(store, worker, task, code, *, public):
    kind = "public" if public else "full"
    identity = (task["task_id"], sha256(code.encode()).hexdigest())
    cached = store.get(kind, *identity)
    if cached is not None:
        return cached
    scope = {"benchmark": "mbpp-original", "setup": task.get("test_setup_code", ""),
             "tests": task["test_list"][:1] if public else task["test_list"]}
    result = worker.call("base", {"case": scope, "code": code})
    if result["status"] not in ("pass", "fail", "timeout"):
        raise ValueError("Invalid execution result")
    store.put(kind, identity, result)
    return result


def generate_all(store, tasks, ids, worker, client, config):
    def generate(key):
        task = tasks[key]
        visible = {"task_id": key, "text": task["text"], "test_setup_code": task.get("test_setup_code", ""),
                   "test_list": task["test_list"][:1]}
        # The parent holds the run lock. Each task owns disjoint keys and a private connection.
        local = RunStore(store.path)
        with closing(sqlite3.connect(store.path / "run.sqlite3", timeout=90)) as local.db:
            run_task(visible, local, worker, client, config["model"], config["seed"])
        return key

    with ThreadPoolExecutor(max_workers=config.get("parallel_tasks", 1)) as pool:
        jobs = [pool.submit(generate, key) for key in ids]
        try:
            for i, job in enumerate(as_completed(jobs), 1):
                print(f"Frozen MBPP {job.result()} ({i}/{len(ids)})", flush=True)
        finally:
            for job in jobs:
                job.cancel()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-file", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--split", choices=["validation", "test"], required=True)
    parser.add_argument("--reuse-controls", type=Path, help="Read-only verified archive of the five fixed methods")
    args = parser.parse_args()
    config = read_json(args.config)
    worker = DockerWorker(config["sandbox"])
    client = ChatClient(config["model"])
    raw = args.dataset_file.read_bytes()
    if sha256(raw).hexdigest() != "ccf64ceae9c5403bf50a044cb6d505bfd2a2963ee58338ba268fd65beab92a9f":
        raise ValueError("Unexpected MBPP file checksum")
    tasks = {row["task_id"]: row for row in map(json.loads, raw.splitlines())}
    ids = list(range(511, 531) if args.split == "validation" else range(11, 511))
    if len(tasks) != 974 or any(len(tasks[i]["test_list"]) != 3 for i in ids):
        raise ValueError("Expected original MBPP release")
    with RunStore(args.run_dir) as store:
        manifest = {
            "config": config, "image_id": worker.image_id, "task_ids": ids, "methods": list(METHODS),
            "dataset_sha256": sha256(raw).hexdigest(), "protocol_sha256": protocol_digest(),
            "split": args.split, "debug_turns": TURNS, "refine_rounds": REFINEMENTS,
            "refine_version": self_refine.VERSION, "refine_attempts": self_refine.ATTEMPTS,
        }
        if args.reuse_controls:
            manifest["controls_sha256"] = frozen.import_controls(
                args.reuse_controls, store, manifest, args.dataset_file, tasks)
        freeze_manifest(store, manifest)
        for i in ids:
            task = tasks[i]
            if assess(store, worker, task, task["code"], public=False)["status"] != "pass":
                raise ValueError(f"Reference failed on MBPP {i}")
        generate_all(store, tasks, ids, worker, client, config)
        write_jsonl(store.path / "calls.jsonl", store.records("calls"))
        counts = dict.fromkeys(METHODS, 0)
        for row in store.records("final"):
            result = assess(store, worker, tasks[row["task_id"]], row["code"], public=False)
            counts[row["method"]] += result["status"] == "pass"
            identity = (row["task_id"], row["method"])
            if store.get("scored", *identity) is None:
                store.put("scored", identity, {**row, "status": result["status"]})
        if args.reuse_controls and frozen.control_digest(store.db) != manifest["controls_sha256"]:
            raise ValueError("Frozen controls changed during run")
        write_jsonl(store.path / "scored.jsonl", store.records("scored"))
        if len(list(store.records("scored"))) != len(ids) * len(METHODS):
            raise ValueError("Incomplete score grid")
        write_json(store.path / "summary.json", {"n": len(ids), "passes": counts})


if __name__ == "__main__":
    main()
