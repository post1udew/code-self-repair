import gzip
import json
import mmap
import random
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from hashlib import file_digest, sha256
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from code_repair import hard
from code_repair.schema import Task
from code_repair.store import read_json, write_json


EVALPLUS_VERSION = "0.3.1"


@dataclass(frozen=True)
class BenchmarkRelease:
    label: str
    archive_name: str
    version: str
    sha256: str
    size: int
    dev_size: int
    eval_size: int

    @property
    def url(self) -> str:
        return (
            f"https://github.com/evalplus/{self.archive_name.lower()}_release/"
            f"releases/download/{self.version}/{self.archive_name}.jsonl.gz"
        )


BENCHMARKS = {
    "mbpp": BenchmarkRelease(
        "MBPP+", "MbppPlus", "v0.2.0",
        "af43697e8791c4c149bdfd6b489d8b5412507551ac20e28a439f650b8225db63",
        378, 20, 200,
    ),
    "humaneval": BenchmarkRelease(
        "HumanEval+", "HumanEvalPlus", "v0.1.10",
        "272720b90ac375502c8ed23cd791c2a93dfb22a911641a494da74a426c09f101",
        164, 10, 154,
    ),
}
VERSION = BENCHMARKS["mbpp"].version
ARCHIVE_SHA256 = BENCHMARKS["mbpp"].sha256


def read_release(archive_path: Path | None = None, *, benchmark: str = "mbpp") -> dict:
    release = BENCHMARKS[benchmark]
    if archive_path is None:
        try:
            with urlopen(release.url, timeout=60) as response:
                archive = response.read()
        except (URLError, TimeoutError) as exc:
            raise RuntimeError(
                f"Could not download {release.label}. Download the pinned archive and pass --dataset-file."
            ) from exc
    else:
        archive = archive_path.read_bytes()
    if sha256(archive).hexdigest() != release.sha256:
        raise ValueError(f"Dataset SHA-256 differs from the pinned {release.label} {release.version} release.")
    problems = {}
    for line in gzip.decompress(archive).decode("utf-8").splitlines():
        if line.strip():
            problem = json.loads(line)
            problems[problem["task_id"]] = problem
    if len(problems) != release.size:
        raise ValueError(f"Expected {release.size} distinct tasks; got {len(problems)}.")
    return problems


def make_splits(problems: dict, seed: int, *, benchmark: str = "mbpp") -> dict[str, list[str]]:
    release = BENCHMARKS[benchmark]
    ids = sorted(problems)
    random.Random(seed).shuffle(ids)
    dev_end = release.dev_size
    eval_end = dev_end + release.eval_size
    return {"dev": sorted(ids[:dev_end]), "eval": sorted(ids[dev_end:eval_end])}


def verify_splits(splits: dict, seed: int, directory: Path, *, benchmark: str = "mbpp") -> None:
    for name, ids in splits.items():
        committed = read_json(directory / f"{name}.json")
        expected = {"dataset_sha256": BENCHMARKS[benchmark].sha256, "seed": seed, "task_ids": ids}
        if committed != expected:
            raise ValueError(f"{name}.json does not match the pinned release and split seed.")


def prepare(problems: dict, splits: dict, seed: int, directory: Path, worker, *,
            benchmark: str = "mbpp") -> dict:
    release = BENCHMARKS[benchmark]
    ids = [task_id for split in splits.values() for task_id in split]
    selected = [problems[task_id] for task_id in ids]
    oracles = worker.call("prepare", {"benchmark": benchmark, "problems": selected})
    if set(oracles) != {"base", "plus"} or any(set(cases) != set(ids) for cases in oracles.values()):
        raise RuntimeError("The sandbox returned an incomplete oracle bundle.")
    tasks = {task_id: asdict(Task(task_id, problems[task_id]["prompt"], problems[task_id]["entry_point"]))
             for task_id in ids}
    files = {}
    for name, value in {"tasks": tasks, **oracles}.items():
        path = directory / f"{name}.json"
        write_json(path, value)
        with path.open("rb") as stream:
            files[name] = file_digest(stream, "sha256").hexdigest()
    manifest = {
        "benchmark": benchmark,
        "version": release.version,
        "evalplus_version": EVALPLUS_VERSION,
        "dataset_sha256": release.sha256,
        "split_seed": seed,
        "splits": splits,
        "image_id": worker.image_id,
        "files": files,
    }
    write_json(directory / "manifest.json", manifest)
    return manifest


def load_manifest(directory: Path) -> dict:
    manifest = read_json(directory / "manifest.json")
    name = manifest.get("benchmark")
    if name in hard.VERSIONS:
        if manifest["version"] != hard.VERSIONS[name] or manifest["dataset_sha256"] != hard.release_hash(name):
            raise ValueError("Hard benchmark release mismatch")
        return manifest
    release = BENCHMARKS[manifest.get("benchmark", "mbpp")]
    if (
        manifest["dataset_sha256"] != release.sha256
        or manifest["version"] != release.version
        or manifest["evalplus_version"] != EVALPLUS_VERSION
    ):
        raise ValueError("Prepared data has another dataset or EvalPlus version. Run prepare again.")
    return manifest


def prepared_task_ids(manifest: dict, split: str) -> list[str]:
    if split != "all":
        return manifest["splits"][split]
    ids = sorted({task_id for tasks in manifest["splits"].values() for task_id in tasks})
    if manifest.get("benchmark") in hard.VERSIONS:
        if len(ids) != manifest["size"]:
            raise ValueError("Incomplete hard benchmark")
        return ids
    release = BENCHMARKS[manifest.get("benchmark", "mbpp")]
    if len(ids) != release.size:
        raise ValueError(f"The prepared data does not contain all {release.size} {release.label} tasks.")
    return ids


class IndexedCases(Mapping):
    """Index the top-level members emitted by the two-space JSON writer."""

    _member = re.compile(rb'^  ("(?:[^"\\]|\\.)+"): ', re.MULTILINE)

    def __init__(self, path: Path):
        self.path = path
        self.cached = None
        with path.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
            members = [(json.loads(match[1]), match.start(), match.end())
                       for match in self._member.finditer(data)]
            end = data.rfind(b"\n}")
        self.offsets = {
            key: (start, members[index + 1][1] if index + 1 < len(members) else end)
            for index, (key, _, start) in enumerate(members)
        }

    def __getitem__(self, key):
        if self.cached is None or self.cached[0] != key:
            start, end = self.offsets[key]
            with self.path.open("rb") as stream:
                stream.seek(start)
                value = json.loads(stream.read(end - start).rstrip().removesuffix(b","))
            self.cached = (key, value)
        return self.cached[1]

    def __iter__(self):
        return iter(self.offsets)

    def __len__(self):
        return len(self.offsets)

    def __contains__(self, key):
        return key in self.offsets


def load_bundle(directory: Path, manifest: dict, name: str) -> Mapping:
    path = directory / f"{name}.json"
    with path.open("rb") as stream:
        digest = file_digest(stream, "sha256").hexdigest()
    if digest != manifest["files"][name]:
        raise ValueError(f"Prepared {name} bundle differs from the manifest. Run prepare again.")
    if name == "plus":
        return IndexedCases(path)
    return read_json(path)
