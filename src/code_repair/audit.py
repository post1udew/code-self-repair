"""Paired, offline diagnostics from frozen exports. Never execute candidate code."""
import argparse
import ast
import json
from collections import Counter
from math import comb
from pathlib import Path


def exact_pair(wins, losses):
    n = wins + losses
    tail = sum(comb(n, k) for k in range(min(wins, losses) + 1))
    return min(1.0, 2 * tail / 2**n)


def has_assert(source):
    try:
        return any(isinstance(node, ast.Assert) for node in ast.parse(source).body)
    except SyntaxError:
        return False


def audit(path, held_out=False):
    def read(name):
        with (path / name).open(encoding="utf8") as stream:
            for line in stream:
                yield json.loads(line)

    manifest = json.loads((path / "manifest.json").read_text(encoding="utf8"))
    prepared = manifest["prepared"]
    excluded = set(prepared.get("reference_failures", []))
    if held_out:
        dev = prepared["splits"]["dev"]
        if not dev:
            # The first full MBPP export flattened the original partitions.
            split = json.loads(Path("data/splits/dev.json").read_text(encoding="utf8"))
            if split["dataset_sha256"] != prepared["dataset_sha256"] or split["seed"] != prepared["split_seed"]:
                raise ValueError("Missing matching development split")
            dev = split["task_ids"]
        excluded.update(dev)
    ids = set(manifest["task_ids"]) - excluded
    if not ids:
        raise ValueError("No eligible tasks")
    scores = {(r["task_id"], r["method"], r["round"]): r for r in read("scored.jsonl")}
    calls = {(r["task_id"], r["method"], r["round"], r["phase"]): r for r in read("calls.jsonl")}
    initial = {t: scores[t, "B0", 0] for t in ids}
    failures = {t for t in ids if not initial[t]["strict_pass"]}
    public = {t for t in ids if not initial[t]["base_pass"]}
    flags = set()
    truncated = 0
    repeats = []
    diagnostics = Counter()
    for t in sorted(ids):
        review = calls[t, "M1", 1, "review"]
        if initial[t]["code"] not in review["prompt"]:
            raise ValueError(f"Initial code missing from review for {t}")
        if review["text"].strip() != "NO_CHANGE":
            flags.add(t)
            truncated += review["finish_reason"] == "length"
        first = calls.get((t, "M2", 1, "repair"))
        second = calls.get((t, "M2", 2, "repair"))
        if first:
            feedback = scores[t, "M2", 1]["feedback"]
            if feedback.startswith("{"):
                error = json.loads(feedback).get("exception", "output mismatch")
                diagnostics[error.split(":")[0]] += 1
        fields = ("model", "prompt", "seed", "temperature", "top_p", "max_tokens")
        if first and second and all(first[k] == second[k] for k in fields):
            repeats.append(first["text"] == second["text"])
    passed = {m: {t for t in ids if scores[t, m, 2]["strict_pass"]} for m in ("B0", "B1", "M1", "M2")}
    pairs = {}
    for a, b in (("M2", "M1"), ("B1", "M2"), ("B1", "B0")):
        wins = len(passed[a] - passed[b])
        losses = len(passed[b] - passed[a])
        pairs[f"{a}-{b}"] = dict(wins=wins, losses=losses, p_raw=exact_pair(wins, losses))
    return {
        "run": path.name, "n": len(ids), "initial_errors": len(failures),
        "public_errors": len(public), "initial_top_level_asserts": sum(has_assert(r["code"]) for r in initial.values()),
        "review_flags_on_errors": len(flags & failures), "review_flags_on_correct": len(flags - failures),
        "truncated_first_reviews": truncated, "repeated_requests": len(repeats),
        "identical_replies_to_repeats": sum(repeats), "first_diagnostics": diagnostics,
        "methods": {m: dict(fixes=len(group & failures), regressions=len(passed["B0"] - group),
                            public_to_strict=len(group & public),
                            public_to_public=sum(scores[t, m, 2]["base_pass"] for t in public))
                    for m, group in passed.items()},
        "paired_exact_mcnemar": pairs,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+")
    parser.add_argument("--held-out", action="store_true", help="Exclude the prepared development IDs")
    args = parser.parse_args()
    print(json.dumps([audit(path, args.held_out) for path in args.runs], indent=2))
