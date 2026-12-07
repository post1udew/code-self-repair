import gzip
import json
import random
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from code_repair.schema import Task
from code_repair.store import read_json, write_json


VERSION = "v0.2.0"
EVALPLUS_VERSION = "0.3.1"
ARCHIVE_SHA256 = "af43697e8791c4c149bdfd6b489d8b5412507551ac20e28a439f650b8225db63"
ARCHIVE_URL = f"https://github.com/evalplus/mbppplus_release/releases/download/{VERSION}/MbppPlus.jsonl.gz"
SPLIT_SIZES = {"dev": 20, "eval": 200}


def read_release(archive_path: Path | None = None) -> dict:
    if archive_path is None:
        try:
            with urlopen(ARCHIVE_URL, timeout=60) as response:
                archive = response.read()
        except (URLError, TimeoutError) as exc:
            raise RuntimeError("Could not download MBPP+. Download the pinned archive and pass --dataset-file.") from exc
    else:
        archive = archive_path.read_bytes()
    if sha256(archive).hexdigest() != ARCHIVE_SHA256:
        raise ValueError(f"Dataset SHA-256 differs from the pinned MBPP+ {VERSION} release.")
    problems = {}
    for line in gzip.decompress(archive).decode("utf-8").splitlines():
        if line.strip():
            problem = json.loads(line)
            problems[problem["task_id"]] = problem
    if len(problems) != 378:
        raise ValueError(f"Expected 378 distinct tasks; got {len(problems)}.")
    return problems


def make_splits(problems: dict, seed: int) -> dict[str, list[str]]:
    ids = sorted(problems)
    random.Random(seed).shuffle(ids)
    dev_end = SPLIT_SIZES["dev"]
    eval_end = dev_end + SPLIT_SIZES["eval"]
    return {"dev": sorted(ids[:dev_end]), "eval": sorted(ids[dev_end:eval_end])}


def verify_splits(splits: dict, seed: int, directory: Path) -> None:
    for name, ids in splits.items():
        committed = read_json(directory / f"{name}.json")
        expected = {"dataset_sha256": ARCHIVE_SHA256, "seed": seed, "task_ids": ids}
        if committed != expected:
            raise ValueError(f"{name}.json does not match the pinned release and split seed.")


def prepare(problems: dict, splits: dict, seed: int, directory: Path, worker) -> dict:
    ids = [task_id for split in splits.values() for task_id in split]
    selected = [problems[task_id] for task_id in ids]
    oracles = worker.call("prepare", {"problems": selected})
    if set(oracles) != {"base", "plus"} or any(set(cases) != set(ids) for cases in oracles.values()):
        raise RuntimeError("The sandbox returned an incomplete oracle bundle.")
    tasks = {task_id: asdict(Task(task_id, problems[task_id]["prompt"], problems[task_id]["entry_point"]))
             for task_id in ids}
    files = {}
    for name, value in {"tasks": tasks, **oracles}.items():
        path = directory / f"{name}.json"
        write_json(path, value)
        files[name] = sha256(path.read_bytes()).hexdigest()
    manifest = {
        "version": VERSION,
        "evalplus_version": EVALPLUS_VERSION,
        "dataset_sha256": ARCHIVE_SHA256,
        "split_seed": seed,
        "splits": splits,
        "image_id": worker.image_id,
        "files": files,
    }
    write_json(directory / "manifest.json", manifest)
    return manifest


def load_manifest(directory: Path) -> dict:
    manifest = read_json(directory / "manifest.json")
    if manifest["dataset_sha256"] != ARCHIVE_SHA256 or manifest["evalplus_version"] != EVALPLUS_VERSION:
        raise ValueError("Prepared data has another dataset or EvalPlus version. Run prepare again.")
    return manifest


def load_bundle(directory: Path, manifest: dict, name: str) -> dict:
    data = (directory / f"{name}.json").read_bytes()
    if sha256(data).hexdigest() != manifest["files"][name]:
        raise ValueError(f"Prepared {name} bundle differs from the manifest. Run prepare again.")
    return json.loads(data)
