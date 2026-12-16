"""Replay archived MBPP decisions without executing code and export paired results."""
import json
import sqlite3
from collections import Counter
from hashlib import sha256
from pathlib import Path

from code_repair import frozen, reproduce, self_refine
from code_repair.audit import audit
from code_repair.store import json_text, read_json, write_json

ROOT = Path("runs/course")


def lines(path):
    with path.open(encoding="utf8") as stream:
        return [json.loads(line) for line in stream]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def paper(path):
    return replay(path, ROOT / "repair-reproduction/data/cdn.jsonl", split="validation")


def replay(path, data, *, split, on_task=None):
    """Rebuild each conversation and selection using the saved public and full checks."""
    require(split in ("validation", "test"), "Unknown split")
    manifest = read_json(path / "manifest.json")
    require(sha256(data.read_bytes()).hexdigest() == manifest["dataset_sha256"], "MBPP changed")
    # f347ae6 archived the original wording, including failures before a test call.
    legacy = manifest["protocol_sha256"] == "4a9562da2dd009946d7eb2388c20264b7ea15b915f15d09ca5e1ffe060eb0dbd"
    archived = (legacy and split == "validation") or manifest["protocol_sha256"] in frozen.PREVIOUS
    if not archived:
        require(manifest["protocol_sha256"] == reproduce.protocol_digest()
                and manifest["refine_version"] == self_refine.VERSION
                and manifest["refine_attempts"] == self_refine.ATTEMPTS, "Unknown protocol")
    tasks = {row["task_id"]: row for row in lines(data)}
    ids = list(range(11, 511) if split == "test" else range(511, 531))
    require(manifest["task_ids"] == ids and manifest["split"] == split, "Wrong split")
    calls = lines(path / "calls.jsonl")
    pending = {(c["task_id"], c["method"], c["turn"], c["phase"]): c for c in calls}
    require(len(calls) == len(pending), "Duplicate call")
    rows = lines(path / "scored.jsonl")
    scores = {(r["task_id"], r["method"]): r for r in rows}
    require(len(scores) == len(rows) == len(ids) * len(reproduce.METHODS), "Incomplete grid")
    db = sqlite3.connect((path / "run.sqlite3").resolve().as_uri() + "?mode=ro", uri=True)
    try:
        if split == "test":
            if "controls_sha256" in manifest:
                require(frozen.control_digest(db) == manifest["controls_sha256"], "Modified frozen controls")
            for kind, records in (("calls", pending), ("scored", scores)):
                count = 0
                for key, value in db.execute("SELECT key,value FROM records WHERE kind=?", (kind,)):
                    require(records.get(tuple(json.loads(key))) == json.loads(value), f"Changed {kind} {key}")
                    count += 1
                require(count == len(records), f"Incomplete {kind} archive")
        checks = {(kind, key): json.loads(value) for kind, key, value in db.execute(
            "SELECT kind,key,value FROM records WHERE kind IN ('public','full')")}
    finally:
        db.close()
    totals = Counter()
    outcomes = {}
    for key in ids:
        requests = {}

        def check(code, kind="public"):
            return checks[kind, json_text([key, sha256(code.encode()).hexdigest()])]

        def ask(history, turn, phase, temperature):
            call = pending.pop((key, method, turn, phase))
            config = manifest["config"]
            require(call["messages"] == history and call["temperature"] == temperature
                    and call["top_p"] == 1 and call["max_tokens"] == config["model"]["code_tokens"]
                    and call["seed"] == config["seed"] + key * 100 + turn
                    and call["model"] == config["model"]["name"], f"Request mismatch {key}/{method}")
            requests[method, turn, phase] = call
            return call["text"]

        require(check(tasks[key]["code"], "full")["status"] == "pass", "Reference failure")
        messages = reproduce.initial_messages(tasks[key])
        method = "direct"
        initial = ask(messages, 0, "generate", 0.0)
        winners = []
        for method in reproduce.METHODS:
            code = reproduce.trajectory(method, messages, initial, ask, check,
                                        legacy_feedback=legacy, archived_refine=archived)
            row = scores[key, method]
            require(code == row["code"] and check(code, "full")["status"] == row["status"],
                    f"Decision mismatch {key}/{method}")
            if row["status"] == "pass":
                winners.append(method)
                totals[method] += 1
        outcomes[key] = winners
        if on_task is not None:
            on_task(key, requests, {m: scores[key, m] for m in reproduce.METHODS}, check)
    require(not pending and totals == read_json(path / "summary.json")["passes"], "Inconsistent export")
    costs = {}
    for method in reproduce.METHODS:
        group = [c for c in calls if c["method"] in {"direct", method}]
        costs[method] = dict(calls=len(group), truncated=sum(c["finish_reason"] == "length" for c in group),
                             output_tokens=sum(c["completion_tokens"] for c in group),
                             repair_requests=sum(c["phase"] == "repair" for c in group),
                             load_diagnostics=sum(c["phase"] == "repair" and "module_load" in
                                                  c["messages"][-1]["content"] for c in group))
    return {"passes": totals, "passed_methods_by_id": outcomes, "cost_including_initial": costs,
            "physical_calls": len(calls), "dataset_sha256": manifest["dataset_sha256"],
            "model": manifest["config"]["model"]["name"]}


def engineering(path):
    manifest = read_json(path / "manifest.json")
    prepared = manifest["prepared"]
    excluded = set(prepared["reference_failures"])
    require(set(manifest["task_ids"]) == set(prepared["splits"]["eval"]), "Wrong engineering split")
    require(set(prepared["splits"]["dev"]).isdisjoint(manifest["task_ids"]), "Development overlap")
    used = set(manifest["task_ids"]) - excluded
    rows = lines(path / "scored.jsonl")
    grid = {(r["task_id"], r["method"], r["round"]): r for r in rows}
    require(len(rows) == len(grid) == len(manifest["task_ids"]) * 12, "Invalid engineering grid")
    outcomes = {}
    for key in sorted(used):
        winners = []
        for method in ("B0", "B1", "M1", "M2"):
            require(grid[key, method, 0]["code"] == grid[key, "B0", 0]["code"], "Unpaired initial")
            for turn in range(3):
                row = grid[key, method, turn]
                require(row["generation_base_status"] in (None, row["base_status"]), "Public recheck mismatch")
                require(row["strict_pass"] == (row["base_status"] == row["plus_status"] == "pass"),
                        "Invalid strict pass")
            if grid[key, method, 2]["strict_pass"]:
                winners.append(method)
        outcomes[key] = winners
    result = audit(path, held_out=True)
    result["passed_methods_by_id"] = outcomes
    result["excluded_eval"] = sorted(excluded.intersection(manifest["task_ids"]))
    result["model"] = manifest["config"]["model"]["name"]
    return result


if __name__ == "__main__":
    results = {}
    for model in ("4b", "7b"):
        results[model] = {
            "mbpp_validation": paper(ROOT / f"repair-reproduction/runs/{model}-validation-v2"),
            "engineering_eval": engineering(ROOT / f"repair-hard/runs/{model}-bigcodebench-hard-eval"),
        }
    require(results["4b"]["engineering_eval"]["passed_methods_by_id"].keys() ==
            results["7b"]["engineering_eval"]["passed_methods_by_id"].keys(), "Different tasks")
    write_json(Path("results/course.json"), results)
