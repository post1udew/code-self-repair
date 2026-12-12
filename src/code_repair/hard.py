"""Pinned, streaming adapters for the two harder benchmarks."""
import ast
import json
import random
from hashlib import file_digest, sha256
from pathlib import Path

from code_repair.store import write_json

LIVE = "livecodebench"
BIG = "bigcodebench-hard"
VERSIONS = {LIVE: "release_v6-medium", BIG: "v0.1.4-instruct"}
FILES = {
    LIVE: {
        "test.jsonl": "2bd02b38beb48e8c46b5b9987095d999ff38cd8efc255ea5d58974317c48f63f",
        "test2.jsonl": "095df7c5daf15f882c51a9deb84085cff1e073495a5dbcf95015a564d485f3a3",
        "test3.jsonl": "28ed26cc83363ce3f1fe2d5fad9f8393077beb1907b167a31bd3b32f80801b79",
        "test4.jsonl": "d711138ddaebfcf5f8ec6a4283ee677298c0f5c5d374a235af92aaf0584510da",
        "test5.jsonl": "7f77571c2a6df0c2a72a3277650309f67e01e0008e18117e624633df53f81214",
        "test6.jsonl": "bb4c364f71921c4495a6ad15abe1a927350b720009f4933e2e71f8af0f6fd1f5",
    },
    BIG: {"v0.1.4-00000-of-00001.parquet": "73a4270b43feb81abefad7bb1b592937c768ea45c3263bedc1cabd30a9a6ce79"},
}


def release_hash(name):
    return sha256(json.dumps(FILES[name], sort_keys=True).encode()).hexdigest()


def split_tests(source):
    tree = ast.parse(source)
    suite = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "TestCases")
    methods = sorted(node.name for node in suite.body
                     if isinstance(node, ast.FunctionDef) and node.name.startswith("test"))
    if len(set(methods)) < 2:
        raise ValueError("Need at least two independent tests.")
    original = suite.body
    for selected in (methods[:1], methods[1:]):
        suite.body = [node for node in original if not isinstance(node, ast.FunctionDef)
                      or node.name not in methods or node.name in selected]
        yield {"benchmark": BIG, "source": ast.unparse(tree), "methods": selected}


def records(name, source):
    for filename, expected in FILES[name].items():
        path = source / filename if source.is_dir() else source
        with path.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(f"Checksum mismatch for {path}")
        if name == BIG:
            import pyarrow.parquet as pq

            for row in pq.read_table(path).to_pylist():
                public, hidden = split_tests(row["test"])
                yield (row["task_id"], row["instruct_prompt"], row["entry_point"],
                       public, hidden, row["code_prompt"] + row["canonical_solution"])
        else:
            with path.open("rb") as stream:
                for line in stream:
                    row = json.loads(line)
                    if row["difficulty"] != "medium":
                        continue
                    key = f"LiveCodeBench/{row['platform']}/{row['question_id']}"
                    tests = json.loads(row["public_test_cases"])
                    method = json.loads(row["metadata"]).get("func_name")
                    entry = "Solution." + method if method else "<stdin>"
                    prompt = row["question_content"] + "\n" + row["starter_code"]
                    scope = {"benchmark": LIVE, "method": method}
                    if not row["private_test_cases"]:
                        raise ValueError(f"Missing tests for {key}")
                    yield (key, prompt, entry, dict(scope, tests=tests),
                           dict(scope, packed=row["private_test_cases"]), None)


def prepare(name, source: Path, directory: Path, seed, worker):
    directory.mkdir(parents=True, exist_ok=True)
    tasks, base, failed = {}, {}, {}
    temporary = directory / "plus.json.tmp"
    with temporary.open("w", encoding="utf8", newline="\n") as stream:
        stream.write("{")
        for key, prompt, entry, public, hidden, reference in records(name, source):
            if key in tasks:
                raise ValueError(f"Duplicate {key}")
            if reference:
                result = worker.call("score", {"task_id": key, "code": reference,
                                               "base": public, "plus": hidden, "reference": True})
                if result["base_status"] != "pass" or result["plus_status"] != "pass":
                    failed[key] = result
                    print(key, result, flush=True)
            if tasks:
                stream.write(",")
            stream.write("\n  " + json.dumps(key) + ": " + json.dumps(hidden))
            tasks[key] = dict(task_id=key, prompt=prompt, entry_point=entry)
            base[key] = public
        stream.write("\n}\n")
    if failed:
        write_json(directory / "reference_failures.json", failed)
        print(f"Reference failures excluded from analysis: {len(failed)}", flush=True)
    if len(tasks) <= 20 or (name == BIG and len(tasks) != 148):
        raise ValueError("Incomplete release")
    temporary.replace(directory / "plus.json")
    write_json(directory / "tasks.json", tasks)
    write_json(directory / "base.json", base)
    ids = sorted(tasks)
    random.Random(seed).shuffle(ids)
    files = {}
    for bundle in ("tasks", "base", "plus"):
        with (directory / f"{bundle}.json").open("rb") as stream:
            files[bundle] = file_digest(stream, "sha256").hexdigest()
    write_json(directory / "manifest.json", {
        "benchmark": name, "version": VERSIONS[name], "dataset_sha256": release_hash(name),
        "split_seed": seed, "splits": {"dev": sorted(ids[:20]), "eval": sorted(ids[20:])},
        "reference_failures": sorted(failed),
        "no_public_tests": sorted(key for key in ids if base[key].get("tests") == []),
        "size": len(ids), "image_id": worker.image_id, "files": files,
    })
    print(f"Prepared {len(ids)} {name} tasks")
