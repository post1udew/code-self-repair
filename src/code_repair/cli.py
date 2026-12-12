import argparse
import sqlite3
import sys
from pathlib import Path
from urllib.parse import urlsplit

from code_repair import dataset, hard
from code_repair.llm import ChatClient
from code_repair.public_runner import DockerWorker
from code_repair.schema import ROUNDS, Task
from code_repair.store import RunStore, read_json, write_json, write_jsonl


def read_settings(path: Path) -> dict:
    settings = read_json(path)
    if settings["rounds"] != ROUNDS:
        raise ValueError(f"The protocol requires {ROUNDS} rounds.")
    url = urlsplit(settings["model"]["base_url"])
    if url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password or url.query or url.fragment:
        raise ValueError("Set model.base_url to an HTTP(S) API base without credentials, query, or fragment.")
    return settings


def prepare_command(args) -> None:
    settings = read_settings(args.config)
    worker = DockerWorker(settings["sandbox"])
    benchmark = args.benchmark
    if benchmark in hard.VERSIONS:
        if not args.dataset_file or args.splits:
            raise ValueError("Provide --dataset-file for the pinned release and use the built-in splits.")
        hard.prepare(benchmark, args.dataset_file, args.data_dir, settings["split_seed"], worker)
        return
    release = dataset.BENCHMARKS[benchmark]
    split_dir = args.splits or Path("data/splits")
    if args.splits is None and benchmark != "mbpp":
        split_dir /= benchmark
    problems = dataset.read_release(args.dataset_file, benchmark=benchmark)
    splits = dataset.make_splits(problems, settings["split_seed"], benchmark=benchmark)
    dataset.verify_splits(splits, settings["split_seed"], split_dir, benchmark=benchmark)
    if args.all_tasks:
        remaining = sorted(problems.keys() - set(splits["dev"]) - set(splits["eval"]))
        if remaining:
            splits["remaining"] = remaining
    n_tasks = sum(len(ids) for ids in splits.values())
    print(f"Preparing reference results for {n_tasks} {release.label} tasks.", flush=True)
    dataset.prepare(problems, splits, settings["split_seed"], args.data_dir, worker, benchmark=benchmark)
    print(f"Prepared {release.label} data in {args.data_dir}.")


def freeze_manifest(store: RunStore, manifest: dict) -> None:
    prior = store.get("meta", "manifest")
    if prior is None:
        store.put("meta", ("manifest",), manifest)
    elif prior != manifest:
        raise ValueError("This directory already has a different dataset, config, split, or prompts. Choose another run directory.")
    write_json(store.path / "manifest.json", manifest)


def run_command(args) -> None:
    from code_repair.methods import run_experiment

    settings = read_settings(args.config)
    prepared = dataset.load_manifest(args.data_dir)
    if settings["split_seed"] != prepared["split_seed"]:
        raise ValueError("The split seed differs from the prepared dataset.")
    task_ids = dataset.prepared_task_ids(prepared, args.split)
    if args.limit is not None:
        if args.split != "dev" or not 1 <= args.limit <= len(task_ids):
            raise ValueError("--limit is available for the dev split and must be within its size.")
        task_ids = task_ids[:args.limit]

    worker = DockerWorker(settings["sandbox"])
    if worker.image_id != prepared["image_id"]:
        raise ValueError("The Docker image differs from the image that prepared the dataset. Run prepare again or use the original image.")
    tasks = dataset.load_bundle(args.data_dir, prepared, "tasks")
    base = dataset.load_bundle(args.data_dir, prepared, "base")
    tasks = [Task(**tasks[task_id]) for task_id in task_ids]
    prompts = {name: (args.prompts / f"{name}.txt").read_text(encoding="utf-8")
               for name in ("generate", "review", "repair")}
    if prepared.get("benchmark") == hard.LIVE:
        prompts = {name: template.replace("The required top-level function is `$entry_point`.",
                                          "For <stdin> write a complete stdin/stdout program. "
                                          "For Solution.method implement the specified class method. "
                                          "Required interface: $entry_point.")
                   .replace(" or read from standard input", "") for name, template in prompts.items()}
    manifest = {
        "format_version": 1,
        "config": settings,
        "prepared": prepared,
        "split": args.split,
        "task_ids": task_ids,
        "prompts": prompts,
    }
    with RunStore(args.run_dir) as store:
        freeze_manifest(store, manifest)
        try:
            run_experiment(
                store, tasks, settings={**settings["model"], "seed": settings["seed"]},
                prompts=prompts, client=ChatClient(settings["model"]), worker=worker, base_cases=base,
                progress=lambda message: print(message, flush=True),
            )
            if store.get("meta", "generation_complete") is None:
                store.put("meta", ("generation_complete",), True)
        finally:
            for name in ("calls", "rounds", "base_checks"):
                write_jsonl(store.path / f"{name}.jsonl", store.records(name))
    print(f"Candidate trajectories saved in {args.run_dir}.")


def finished_manifest(store: RunStore) -> dict:
    manifest = store.get("meta", "manifest")
    if not manifest or not store.get("meta", "generation_complete"):
        raise ValueError("Finish the run stage for this run directory before evaluating or analyzing it.")
    return manifest


def evaluate_command(args) -> None:
    from code_repair.evaluate import evaluate_run

    with RunStore(args.run_dir) as store:
        manifest = finished_manifest(store)
        prepared = dataset.load_manifest(args.data_dir)
        if prepared != manifest["prepared"]:
            raise ValueError("The prepared dataset differs from the snapshot recorded for this run.")
        worker = DockerWorker(manifest["config"]["sandbox"])
        if worker.image_id != prepared["image_id"]:
            raise ValueError("Scoring requires the original sandbox image recorded for this run.")
        base = dataset.load_bundle(args.data_dir, prepared, "base")
        plus = dataset.load_bundle(args.data_dir, prepared, "plus")
        print(f"Scoring the frozen candidates for {len(manifest['task_ids'])} tasks.", flush=True)
        evaluate_run(store, manifest["task_ids"], base, plus, worker)
    print(f"Scores saved in {args.run_dir}.")


def analyze_command(args) -> None:
    from code_repair.analyze import analyze_run

    with RunStore(args.run_dir) as store:
        manifest = finished_manifest(store)
        excluded = set(manifest["prepared"].get("reference_failures", []))
        valid = [key for key in manifest["task_ids"] if key not in excluded]
        analyze_run(store, valid, manifest["config"]["bootstrap"], plots=not args.no_plots)
    print(f"Analysis saved in {args.run_dir}.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare four code repair strategies on Python benchmarks.")
    stages = parser.add_subparsers(dest="stage", required=True)
    prepare = stages.add_parser("prepare", help="verify the release and prepare reference answers inside Docker")
    prepare.add_argument("--benchmark", choices=[*dataset.BENCHMARKS, *hard.VERSIONS], default="mbpp")
    prepare.add_argument("--dataset-file", type=Path, help="EvalPlus archive, six-shard LiveCodeBench directory or BigCodeBench-Hard parquet")
    prepare.add_argument("--splits", type=Path)
    prepare.add_argument("--all-tasks", action="store_true", help="prepare the entire release")
    prepare.set_defaults(command=prepare_command)

    run = stages.add_parser("run", help="generate or resume all four trajectories")
    run.add_argument("--split", choices=("dev", "eval", "all"), required=True)
    run.add_argument("--limit", type=int, help="run only the first N development tasks")
    run.add_argument("--prompts", type=Path, default=Path("prompts"))
    run.set_defaults(command=run_command)

    evaluate = stages.add_parser("evaluate", help="score the frozen candidates with the prepared benchmark")
    evaluate.set_defaults(command=evaluate_command)

    analyze = stages.add_parser("analyze", help="write paired results and plots")
    analyze.add_argument("--no-plots", action="store_true", help="write data tables without requiring matplotlib")
    analyze.set_defaults(command=analyze_command)

    for stage in (prepare, run):
        stage.add_argument("--config", type=Path, default=Path("configs/experiment.json"))
    for stage in (prepare, run, evaluate):
        stage.add_argument("--data-dir", type=Path, default=Path("data/prepared"))
    for stage in (run, evaluate, analyze):
        stage.add_argument("--run-dir", type=Path, required=True)

    args = parser.parse_args(argv)
    try:
        args.command(args)
    except (OSError, RuntimeError, ValueError, KeyError, sqlite3.Error) as exc:
        print(f"{args.stage}: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print(f"{args.stage}: interrupted. Completed work remains saved.", file=sys.stderr)
        return 130
    return 0
