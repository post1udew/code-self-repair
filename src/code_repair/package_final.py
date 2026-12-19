"""Export the final MBPP+ tables and the delivery package from the two matched runs."""
import argparse
import csv
import gzip
import io
import json
import sqlite3
import sys
import tarfile
from collections import Counter
from hashlib import sha256
from pathlib import Path

from code_repair import mbppplus, self_refine
from code_repair.course import lines, require
from code_repair.store import read_json, write_text

MODELS = ("instruct", "thinking")
METHODS = mbppplus.METHODS
PACKAGE = "code-self-repair-final-results"
PACKAGE_DATE = "2026-12-19"
RUN_FILES = ("calls.jsonl", "manifest.json", "run.sqlite3", "scored.jsonl", "summary.json")
FINAL_FIELDS = ("model", "task_id", "method", "status", "base_status", "plus_status", "public_index")
SUMMARY_FIELDS = ("model", "method", "tasks", "passes", "pass_rate", "fixes", "regressions", "net_gain",
                  "calls", "completion_tokens", "truncated_calls", "empty_calls")


def load_run(runs_root, model):
    """Accept one run only when its frozen manifest matches the current protocol."""
    path = runs_root / f"mbppplus-{model}"
    manifest = read_json(path / "manifest.json")
    require(manifest["config"] == read_json(Path(f"configs/mbppplus-{model}.json")), "Config mismatch")
    require(manifest["split"] == "mbppplus-test" and manifest["excluded"] == sorted(mbppplus.EXCLUDED)
            and manifest["methods"] == list(METHODS) and manifest["debug_turns"] == mbppplus.TURNS
            and manifest["refine_rounds"] == mbppplus.REFINEMENTS
            and manifest.get("protocol_sha256") == mbppplus.protocol_digest()
            and manifest.get("refine_version") == self_refine.VERSION
            and manifest.get("refine_attempts") == self_refine.ATTEMPTS, "Invalid protocol")
    ids = manifest["task_ids"]
    require(ids == sorted(set(ids)) and all(11 <= task_id <= 510 for task_id in ids)
            and not set(ids) & mbppplus.EXCLUDED, "Invalid task list")
    require(set(manifest["public_index"]) == {str(task_id) for task_id in ids}, "Missing public index")
    scored = lines(path / "scored.jsonl")
    expected = {(task_id, method) for task_id in ids for method in METHODS}
    require(len(scored) == len(expected) and {(r["task_id"], r["method"]) for r in scored} == expected,
            "Missing or duplicate outcomes")
    require(all(r["status"] in {"pass", "fail", "timeout"} for r in scored), "Unknown score")
    passed = {m: {r["task_id"] for r in scored if r["method"] == m and r["status"] == "pass"} for m in METHODS}
    require(read_json(path / "summary.json") == {"n": len(ids), "passes": {m: len(v) for m, v in passed.items()}},
            "Summary differs from individual scores")
    costs = {m: Counter() for m in METHODS}
    seen = set()
    for call in lines(path / "calls.jsonl"):
        key = call["task_id"], call["method"], call["turn"], call["phase"]
        require(key not in seen and key[:2] in expected and call["model"] == manifest["config"]["model"]["name"],
                "Unexpected call identity")
        seen.add(key)
        costs[call["method"]].update(tokens=call["completion_tokens"], calls=1,
                                     truncated=int(call["finish_reason"] == "length"),
                                     empty=int(call["missing_answer"]))
    for task_id in ids:
        require((task_id, "direct", 0, "generate") in seen, "Missing initial generation")
        require((task_id, "refine", 1, "feedback") in seen, "Missing first review")
        for method in ("simple", "unit", "explain"):
            require(any((task_id, method, 1, phase) in seen for phase in ("repair", "verify")),
                    "Missing debug call")
    require(sum(cost["calls"] for cost in costs.values()) == len(seen), "Uncounted calls")
    return manifest, {(r["task_id"], r["method"]): r for r in scored}, passed, costs


def load_records(path):
    db = sqlite3.connect(f"file:{path / 'run.sqlite3'}?mode=ro", uri=True)
    try:
        records = {}
        for kind, key, value in db.execute("SELECT kind, key, value FROM records"):
            records.setdefault(kind, {})[tuple(json.loads(key))] = json.loads(value)
    finally:
        db.close()
    return records


def replay_task(task_id, config, records):
    """Rebuild every candidate from the saved calls and public checks."""
    calls = {key[1:]: value for key, value in records["calls"].items() if key[0] == task_id}
    finals = {key[1]: value["code"] for key, value in records["final"].items() if key[0] == task_id}
    first = calls["direct", 0, "generate"]
    prompt = first["messages"][1]["content"].split("Solve this Python task:\n", 1)[1]
    messages = mbppplus.initial_messages({"prompt": prompt})
    require(messages == first["messages"], f"Prompt construction changed for {task_id}")
    shown = mbppplus.prompt_assertions(prompt)
    consumed, state = set(), {"method": "direct"}

    def ask(history, turn, phase, temperature):
        key = state["method"], turn, phase
        record = calls.get(key)
        require(record is not None and record["messages"] == history, f"Conversation diverged at {task_id} {key}")
        require(record["max_tokens"] == config["model"]["code_tokens"] and record["temperature"] == temperature
                and record["top_p"] == 1.0 and record["seed"] == config["seed"] + task_id * 100 + turn,
                f"Decoding parameters changed at {task_id} {key}")
        consumed.add(key)
        return record["text"]

    def check(code):
        result = records["public"].get((task_id, sha256(code.encode()).hexdigest()))
        require(result is not None, f"Missing public check for {task_id}")
        return result

    initial = ask(messages, 0, "generate", 0.0)
    for method in METHODS:
        state["method"] = method
        require(mbppplus.trajectory(method, messages, initial, ask, check, shown[0] if shown else "") == finals[method],
                f"Selected candidate differs for {task_id} {method}")
    require(consumed == set(calls), f"Unconsumed calls for {task_id}")


def candidate_rows(runs):
    for model in MODELS:
        manifest, scored, _, _ = runs[model]
        for task_id in manifest["task_ids"]:
            for method in METHODS:
                record = scored[task_id, method]
                yield {"model": model, "task_id": task_id, "method": method, "status": record["status"],
                       "base_status": record["base_status"], "plus_status": record["plus_status"],
                       "public_index": manifest["public_index"][str(task_id)]}


def summary_rows(runs):
    """Costs count each strategy's own calls; the shared draft is reported under direct."""
    for model in MODELS:
        manifest, _, passed, costs = runs[model]
        tasks = len(manifest["task_ids"])
        base = passed["direct"]
        for method in METHODS:
            group, cost = passed[method], costs[method]
            fixes, regressions = len(group - base), len(base - group)
            row = {"model": model, "method": method, "tasks": tasks, "passes": len(group),
                   "pass_rate": f"{len(group) / tasks:.6f}",
                   "fixes": "" if method == "direct" else fixes,
                   "regressions": "" if method == "direct" else regressions,
                   "net_gain": "" if method == "direct" else fixes - regressions,
                   "calls": cost["calls"], "completion_tokens": cost["tokens"],
                   "truncated_calls": cost["truncated"], "empty_calls": cost["empty"]}
            yield row


def csv_text(rows, fields):
    """The delivered MBPP+ tables use the csv module's default CRLF terminator."""
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(fields))
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


def package_manifest(runs, original_rows, original_tasks):
    first = runs[MODELS[0]][0]
    prepared = first["prepared"]
    return {
        "package": PACKAGE,
        "date": PACKAGE_DATE,
        "methods": list(METHODS),
        "models": {model: runs[model][0]["config"]["model"]["name"] for model in MODELS},
        "mbpp_original": {
            "tasks": original_tasks,
            "models": len(MODELS),
            "per_task_rows": original_rows,
            "summary_csv": "mbpp-original/final.csv",
            "raw_archive": "mbpp-original/verified-pair.tar.gz",
        },
        "mbppplus": {
            "dataset": f"MBPP+ {prepared['version']} / EvalPlus {prepared['evalplus_version']}",
            "tasks_per_model": len(first["task_ids"]),
            "models": len(MODELS),
            "candidate_rows": len(first["task_ids"]) * len(METHODS) * len(MODELS),
            "excluded_task_ids": sorted(mbppplus.EXCLUDED),
            "generation_output_token_budget": first["config"]["model"]["code_tokens"],
            "summary_csv": "mbppplus/summary.csv",
            "per_candidate_csv": "mbppplus/final.csv",
            "run_directories": [f"mbppplus/runs/mbppplus-{model}" for model in MODELS],
        },
        "presentation_plan": "docs/PRESENTATION_PLAN.md",
    }


def package_readme(manifest):
    plus = manifest["mbppplus"]
    return f"""# Final experiment data package

This package contains the final data used for the course report and presentation.

## Contents

- `mbpp-original/final.csv`: per-task results for {manifest['mbpp_original']['tasks']} MBPP tasks, two models and six strategies.
- `mbpp-original/verified-pair.tar.gz`: archived raw records for the original MBPP runs.
- `mbppplus/final.csv`: unified per-candidate results for {plus['tasks_per_model']} MBPP+ tasks, two models and six strategies ({plus['candidate_rows']:,} rows).
- `mbppplus/summary.csv`: pass counts, repair gains, costs and output-limit statistics by model and strategy.
- `mbppplus/runs/mbppplus-{{instruct,thinking}}/`: final run manifests, calls, scored candidates, summaries and SQLite records.
- `docs/PRESENTATION_PLAN.md`: final six-minute presentation plan and matching report outline.
- `MANIFEST.json`: package scope, model names, task counts and run identifiers.
- `SHA256SUMS`: SHA-256 checksums for all package files.

## Field notes

In `mbppplus/final.csv` and the scored JSONL records:

- `status` is the final result over the complete MBPP+ test suite.
- `base_status` is the result over the base tests only.
- `plus_status` is the result over the additional EvalPlus tests.
- `public_index` identifies the base input corresponding to the assertion shown in the prompt.
- Candidate source code is stored in `scored.jsonl`; full model interactions are stored in `calls.jsonl`.

All MBPP+ results in this package come from the final runs with an {plus['generation_output_token_budget']}-token generation budget. Task {plus['excluded_task_ids'][0]} is excluded and is recorded in both run manifests. No partial rerun data is mixed into these results.
"""


def build_package(entries, target):
    """Write a deterministic archive: sorted members, fixed metadata, no timestamps."""
    members = {}
    for name, value in entries.items():
        members[name] = value if isinstance(value, bytes) else value.encode("utf-8")
    checksums = "".join(f"{sha256(members[name]).hexdigest()}  {name}\n" for name in sorted(members))
    members["SHA256SUMS"] = checksums.encode("utf-8")
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w") as archive:
                for name in sorted(members):
                    info = tarfile.TarInfo(f"{PACKAGE}/{name}")
                    info.size, info.mtime, info.mode = len(members[name]), 0, 0o644
                    archive.addfile(info, io.BytesIO(members[name]))
    return checksums


def main(runs_root, package):
    runs = {model: load_run(runs_root, model) for model in MODELS}
    for field in ("protocol_sha256", "image_id", "dataset_sha256", "task_ids"):
        require(runs[MODELS[0]][0][field] == runs[MODELS[1]][0][field], f"Different {field}")
    for model in MODELS:
        records = load_records(runs_root / f"mbppplus-{model}")
        for task_id in runs[model][0]["task_ids"]:
            replay_task(task_id, runs[model][0]["config"], records)
        print(f"Replayed {len(runs[model][0]['task_ids'])} tasks for {model}.", file=sys.stderr, flush=True)
    final_csv = csv_text(candidate_rows(runs), FINAL_FIELDS)
    summary_csv = csv_text(summary_rows(runs), SUMMARY_FIELDS)
    write_text(Path("results/mbppplus-final.csv"), final_csv)
    write_text(Path("results/mbppplus-summary.csv"), summary_csv)
    if not package:
        return
    original = Path("results/final.csv").read_text(encoding="utf-8")
    original_rows = list(csv.DictReader(io.StringIO(original)))
    original_tasks = len({row["task_id"] for row in original_rows})
    manifest = package_manifest(runs, len(original_rows), original_tasks)
    manifest_text = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    write_text(Path("results/final-results-manifest.json"), manifest_text)
    entries = {
        "MANIFEST.json": manifest_text,
        "README.md": package_readme(manifest),
        "docs/PRESENTATION_PLAN.md": Path("PRESENTATION_PLAN.md").read_text(encoding="utf-8"),
        "mbpp-original/final.csv": original,
        "mbpp-original/verified-pair.tar.gz": Path("results/verified-pair.tar.gz").read_bytes(),
        "mbppplus/final.csv": final_csv,
        "mbppplus/summary.csv": summary_csv,
    }
    for model in MODELS:
        for name in RUN_FILES:
            entries[f"mbppplus/runs/mbppplus-{model}/{name}"] = (runs_root / f"mbppplus-{model}" / name).read_bytes()
    checksums = build_package(entries, Path("results") / f"{PACKAGE}.tar.gz")
    print(checksums, end="")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs-root", type=Path, default=Path("runs"),
                        help="Directory holding mbppplus-instruct and mbppplus-thinking")
    parser.add_argument("--package", action="store_true",
                        help="Also rebuild results/code-self-repair-final-results.tar.gz")
    args = parser.parse_args()
    main(args.runs_root, args.package)
