"""Paired task-level analysis, with matplotlib loaded only when requested."""

import csv
import io
import random

from code_repair.evaluate import frozen_grid
from code_repair.schema import METHODS, ROUNDS
from code_repair.store import write_json, write_text


def _rate(count, denominator):
    return count / denominator if denominator else None


def _percentile(values, fraction):
    position = (len(values) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(values) - 1)
    return values[lower] + (values[upper] - values[lower]) * (position - lower)


def _paired_ci(differences, replicates, rng):
    n = len(differences)
    # Scores are paired by task before resampling task indices.
    samples = sorted(sum(differences[rng.randrange(n)] for _ in range(n)) / n
                     for _ in range(replicates))
    return [_percentile(samples, 0.025), _percentile(samples, 0.975)]


def _cost(calls):
    return {
        "prompt_tokens": sum(call["prompt_tokens"] for call in calls),
        "completion_tokens": sum(call["completion_tokens"] for call in calls),
        "total_tokens": sum(call["prompt_tokens"] + call["completion_tokens"] for call in calls),
        "model_calls": len(calls),
        "elapsed_seconds": sum(call["elapsed_seconds"] for call in calls),
    }


def _execution_cost(records, task_ids):
    records = [record for record in records if record["task_id"] in task_ids]
    return {"checks": len(records), "elapsed_seconds": sum(record["elapsed_seconds"] for record in records)}


def analyze_run(store, task_ids, bootstrap, *, plots=True):
    """Write summary.json/table.csv and optionally three PNG plots.

    Rates are fractions; undefined conditional rates are null (blank in CSV).
    Token totals simulate each method independently, charging shared B0 initial
    generation once per strategy. Incremental totals exclude initial generation.
    """
    task_ids = list(task_ids)
    candidates = frozen_grid(store, task_ids)
    scores = {}
    for candidate in candidates:
        key = (candidate["task_id"], candidate["method"], candidate["round"])
        row = store.get("scored", *key)
        if row is None or row.get("code_sha256") != candidate["code_sha256"]:
            raise ValueError(f"Missing or stale offline score: {key}.")
        for field in ("base_status", "plus_status"):
            if row.get(field) not in {"pass", "fail", "timeout"}:
                raise ValueError(f"Invalid offline status: {key}/{field}.")
        expected = row["base_status"] == "pass" and row["plus_status"] == "pass"
        if row.get("strict_pass") is not expected:
            raise ValueError(f"Invalid strict score: {key}.")
        scores[key] = row
    replicates = bootstrap["replicates"]
    if not isinstance(replicates, int) or isinstance(replicates, bool) or replicates < 1:
        raise ValueError("Bootstrap replicates must be a positive integer.")
    task_id_set = set(task_ids)
    calls = [call for call in store.records("calls") if call["task_id"] in task_id_set]
    for call in calls:
        for field in ("prompt_tokens", "completion_tokens", "elapsed_seconds"):
            if not isinstance(call.get(field), (int, float)) or call[field] < 0:
                raise ValueError(f"Invalid call accounting: {field}.")
    initial_calls = [call for call in calls if call["method"] == "B0" and call["round"] == 0]
    n = len(task_ids)
    table = []
    for method in METHODS:
        original = {task_id: scores[task_id, method, 0]["strict_pass"] for task_id in task_ids}
        original_pass = sum(original.values())
        original_fail = n - original_pass
        initial_gap = sum(scores[t, method, 0]["base_status"] == "pass" and not original[t]
                          for t in task_ids)
        public_errors = [t for t in task_ids if scores[t, method, 0]["base_status"] != "pass"]
        base_checks = 0
        for round_index in range(ROUNDS + 1):
            current = [scores[t, method, round_index] for t in task_ids]
            strict_count = sum(row["strict_pass"] for row in current)
            base_count = sum(row["base_status"] == "pass" for row in current)
            fixes = sum(not original[t] and scores[t, method, round_index]["strict_pass"] for t in task_ids)
            regressions = sum(original[t] and not scores[t, method, round_index]["strict_pass"] for t in task_ids)
            incremental = [call for call in calls if call["method"] == method
                           and 0 < call["round"] <= round_index]
            base_checks += sum(candidate["base_checks"] for candidate in current)
            repaired = sum(scores[t, method, round_index]["strict_pass"] for t in public_errors)
            row = {
                "initial_base_fail_count": len(public_errors),
                "base_fail_strict_fix_count": repaired,
                "base_fail_strict_fix_rate": _rate(repaired, len(public_errors)),
                "first_review_no_change_count": sum(
                    scores[t, method, 1].get("stop_reason") == "no_change" for t in task_ids
                ) if method == "M1" and round_index else 0,
                "method": method, "round": round_index, "n_tasks": n,
                "strict_pass_count": strict_count, "strict_accuracy": strict_count / n,
                "base_pass_count": base_count, "base_accuracy": base_count / n,
                "base_only_gap_count": base_count - strict_count,
                "base_only_gap": (base_count - strict_count) / n,
                "initial_base_pass_plus_fail_count": initial_gap,
                "original_strict_pass_count": original_pass, "original_strict_fail_count": original_fail,
                "fix_count": fixes, "fix_rate": _rate(fixes, original_fail),
                "regression_count": regressions, "regression_rate": _rate(regressions, original_pass),
                "net_gain_count": fixes - regressions, "net_gain": (fixes - regressions) / n,
                "logical_base_checks": base_checks,
            }
            row.update(_cost(initial_calls + incremental))
            row.update({f"incremental_{key}": value for key, value in _cost(incremental).items()})
            row["tokens_per_strict_pass"] = _rate(row["total_tokens"], strict_count)
            row["completion_tokens_per_strict_pass"] = _rate(row["completion_tokens"], strict_count)
            table.append(row)
    rng = random.Random(bootstrap["seed"])
    paired = []
    for round_index in range(ROUNDS + 1):
        differences = [int(scores[t, "M2", round_index]["strict_pass"])
                       - int(scores[t, "M1", round_index]["strict_pass"]) for t in task_ids]
        paired.append({"round": round_index, "n_tasks": n,
                       "difference": sum(differences) / n,
                       "ci95": _paired_ci(differences, replicates, rng)})
    summary = {
        "format_version": 1, "n_tasks": n, "task_ids": task_ids,
        "strict_definition": "base_status == pass and plus_status == pass",
        "rate_units": "fraction", "undefined_rate": None,
        "cost_accounting": "Shared B0 round-0 calls charged once per simulated strategy; incremental costs exclude them.",
        "bootstrap": {**bootstrap, "unit": "paired task", "interval": "percentile 95%"},
        "m2_minus_m1": paired, "results": table,
        "physical_model_cost": _cost(calls),
        "physical_base_execution": _execution_cost(store.records("base_checks"), task_id_set),
        "physical_offline_scoring": _execution_cost(store.records("assessments"), task_id_set),
    }
    write_json(store.path / "summary.json", summary)
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(table[0]))
    writer.writeheader()
    writer.writerows(table)
    write_text(store.path / "table.csv", output.getvalue())
    if plots:
        _plots(store.path, table)
    return summary


def _plots(path, table):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as exc:
        raise RuntimeError("Plots require the optional dependency: pip install -e '.[plots]'; use --no-plots otherwise.") from exc
    colors = dict(zip(METHODS, ("#687786", "#d88b28", "#3276ad", "#298461")))
    fig, ax = plt.subplots(figsize=(7, 4.5))
    for method in METHODS:
        rows = [row for row in table if row["method"] == method]
        ax.plot([row["round"] for row in rows], [row["strict_accuracy"] for row in rows],
                marker="o", label=method, color=colors[method])
    ax.set(xlabel="Repair round", ylabel="Strict accuracy", xticks=range(ROUNDS + 1), ylim=(0, 1))
    ax.legend()
    fig.tight_layout()
    fig.savefig(path / "trajectories.png", dpi=180)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(7, 4.5))
    final = [row for row in table if row["round"] == ROUNDS]
    positions = list(range(len(final)))
    ax.bar([x - 0.18 for x in positions], [row["fix_count"] for row in final], width=0.36, label="Fixes")
    ax.bar([x + 0.18 for x in positions], [row["regression_count"] for row in final], width=0.36, label="Regressions")
    ax.set(xticks=positions, xticklabels=METHODS, ylabel="Task count", title="Final round changes from original strict result")
    ax.legend()
    fig.tight_layout()
    fig.savefig(path / "fixes_regressions.png", dpi=180)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(7, 4.5))
    for method in METHODS:
        rows = [row for row in table if row["method"] == method]
        ax.plot([row["total_tokens"] for row in rows], [row["strict_accuracy"] for row in rows],
                marker="o", color=colors[method], label=method)
        for row in rows:
            ax.annotate(str(row["round"]), (row["total_tokens"], row["strict_accuracy"]), xytext=(4, 4), textcoords="offset points")
    ax.set(xlabel="Cumulative tokens per simulated strategy", ylabel="Strict accuracy", ylim=(0, 1))
    ax.legend()
    fig.tight_layout()
    fig.savefig(path / "cost_accuracy.png", dpi=180)
    plt.close(fig)
