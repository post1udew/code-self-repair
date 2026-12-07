"""Offline scoring of the complete, frozen candidate grid.

`assessments` is cached by (task_id, SHA256(code)); `scored` is materialized
by (task_id, method, round). Neither scoring nor analysis calls the model.
"""

from hashlib import sha256
from time import monotonic

from code_repair.schema import METHODS, ROUNDS
from code_repair.store import write_jsonl


def frozen_grid(store, task_ids):
    """Validate every candidate before allowing any hidden-test evaluation."""
    task_ids = list(task_ids)
    if not task_ids or len(set(task_ids)) != len(task_ids):
        raise ValueError("Task IDs must be nonempty and unique.")
    rows = []
    for task_id in task_ids:
        initial_digest = None
        for method in METHODS:
            for round_index in range(ROUNDS + 1):
                row = store.get("rounds", task_id, method, round_index)
                if row is None:
                    raise ValueError(f"Incomplete candidate grid: {task_id}/{method}/{round_index}.")
                if (row.get("task_id"), row.get("method"), row.get("round")) != (task_id, method, round_index):
                    raise ValueError("Candidate identity differs from its stored key.")
                if not isinstance(row.get("code"), str):
                    raise ValueError("A candidate must contain a code string.")
                digest = sha256(row["code"].encode("utf-8")).hexdigest()
                if row.get("code_sha256") != digest:
                    raise ValueError(f"Candidate hash mismatch: {task_id}/{method}/{round_index}.")
                if round_index == 0:
                    if method == "B0":
                        initial_digest = digest
                    elif digest != initial_digest:
                        raise ValueError(f"Initial candidate differs from B0: {task_id}/{method}.")
                rows.append(row)
    return rows


def evaluate_run(store, task_ids, base_cases, plus_cases, worker):
    """Score each distinct task/code once, checkpointing after every response.

    Infrastructure failures propagate and leave completed assessments resumable.
    The caller freezes dataset/config identity in the run manifest.
    """
    rows = frozen_grid(store, task_ids)
    # Validate both bundles for the entire grid before the first hidden test.
    for row in rows:
        if row["task_id"] not in base_cases or row["task_id"] not in plus_cases:
            raise ValueError(f"Missing scoring cases for {row['task_id']}.")
    scored = []
    try:
        for row in rows:
            task_id, digest = row["task_id"], row["code_sha256"]
            assessment = store.get("assessments", task_id, digest)
            if assessment is None:
                started = monotonic()
                result = worker.call("score", {
                    "task_id": task_id, "base": base_cases[task_id],
                    "plus": plus_cases[task_id], "code": row["code"],
                })
                for field in ("base_status", "plus_status"):
                    if result.get(field) not in {"pass", "fail", "timeout"}:
                        raise ValueError(f"Invalid sandbox scoring status: {field}.")
                assessment = {
                    "task_id": task_id, "code_sha256": digest,
                    "base_status": result["base_status"], "plus_status": result["plus_status"],
                    "elapsed_seconds": monotonic() - started,
                }
                store.put("assessments", (task_id, digest), assessment)
            if assessment.get("task_id") != task_id or assessment.get("code_sha256") != digest:
                raise ValueError("Assessment cache identity mismatch.")
            if any(assessment.get(field) not in {"pass", "fail", "timeout"}
                   for field in ("base_status", "plus_status")):
                raise ValueError("Invalid cached scoring status.")
            base_pass = assessment["base_status"] == "pass"
            plus_pass = assessment["plus_status"] == "pass"
            record = {**row, **assessment, "generation_base_status": row.get("base_status"),
                      "base_pass": base_pass, "plus_pass": plus_pass,
                      "strict_pass": base_pass and plus_pass}
            key = (task_id, row["method"], row["round"])
            prior = store.get("scored", *key)
            if prior is None:
                store.put("scored", key, record)
            elif prior != record:
                raise ValueError("Stored score differs from the frozen candidate or assessment.")
            scored.append(record)
    finally:
        write_jsonl(store.path / "scored.jsonl", store.records("scored"))
    return scored
