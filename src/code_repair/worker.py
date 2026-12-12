import argparse
import json
import multiprocessing
import os
import reprlib
import sys
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path

from code_repair.dataset import BENCHMARKS
from code_repair.store import json_text
from code_repair.values import LARGE_INTEGER_BITS, decode, encode


FEEDBACK_CHARACTERS = 512
FEEDBACK_BYTES = 4096


def prepare(payload: dict) -> dict:
    benchmark = payload.get("benchmark", "mbpp")
    release = BENCHMARKS[benchmark]
    # The official loader reads its override path when first imported.
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / f"{release.archive_name}.jsonl"
        with path.open("w", encoding="utf-8") as stream:
            for problem in payload["problems"]:
                # The pinned release uses non-finite JSON numbers in some inputs.
                stream.write(json.dumps(problem) + "\n")
        if benchmark == "humaneval":
            os.environ["HUMANEVAL_OVERRIDE_PATH"] = str(path)
            from evalplus.data import get_human_eval_plus

            problems = get_human_eval_plus(version=release.version)
        else:
            os.environ["MBPP_OVERRIDE_PATH"] = str(path)
            from evalplus.data import get_mbpp_plus

            problems = get_mbpp_plus(version=release.version)

    from evalplus.eval._special_oracle import MBPP_OUTPUT_NOT_NONE_TASKS
    from evalplus.gen.util import trusted_exec

    scopes = {"base": {}, "plus": {}}
    for task_id, problem in problems.items():
        entry_point = problem["entry_point"]
        code = problem["prompt"] + problem["canonical_solution"]
        for name, scope in scopes.items():
            inputs = problem[f"{name}_input"]
            expected, ref_time = trusted_exec(
                code, inputs, entry_point, record_time=True,
                output_not_none=benchmark == "mbpp" and entry_point in MBPP_OUTPUT_NOT_NONE_TASKS,
            )
            scope[task_id] = {
                "benchmark": benchmark,
                "entry_point": entry_point,
                "atol": problem["atol"],
                "inputs": encode(inputs),
                "expected": encode(expected),
                "ref_time": ref_time,
            }
    return scopes


def decode_lists_in_place(value):
    """Reuse decoded JSON list storage for unusually large scoring payloads."""
    if isinstance(value, list):
        for index, item in enumerate(value):
            value[index] = decode_lists_in_place(item)
        return value
    return decode(value)


def check_scope(code: str, scope: dict, *, decode_value=decode):
    from evalplus.eval import untrusted_check

    return untrusted_check(
        scope.get("benchmark", "mbpp"), code, decode_value(scope["inputs"]), scope["entry_point"],
        expected=decode_value(scope["expected"]), atol=scope["atol"],
        ref_time=scope["ref_time"], fast_check=True,
    )


def bounded_text(value: str) -> str:
    truncated = value[:FEEDBACK_CHARACTERS]
    if len(value) > FEEDBACK_CHARACTERS:
        truncated = truncated[:-3] + "..."
    return "".join(character if character.isprintable() else " " for character in truncated)


class FeedbackRepr(reprlib.Repr):
    def repr_int(self, value, level):
        bits = value.bit_length()
        if bits > LARGE_INTEGER_BITS:
            return f"<integer with {bits} bits>"
        return super().repr_int(value, level)


def feedback_repr(value) -> str:
    formatter = FeedbackRepr()
    formatter.maxstring = 256
    formatter.maxother = 256
    formatter.maxlist = 12
    formatter.maxtuple = 12
    return bounded_text(formatter.repr(value))


def exception_text(error: BaseException) -> str:
    from evalplus.eval.utils import TimeoutException

    if isinstance(error, TimeoutException):
        return "Timeout: diagnostic replay exceeded the per-test time limit."
    name = type(error).__name__
    if isinstance(error, SyntaxError):
        return bounded_text(f"{name} on line {error.lineno}: {error.msg}")
    if type(error) in (
        TypeError, ValueError, IndexError, KeyError, NameError, AttributeError,
        ZeroDivisionError, OverflowError,
    ):
        return bounded_text(f"{name}: {error}")
    return bounded_text(name)


def replay_in_child(code, entry_point, inputs, limits, directory, response):
    from evalplus.eval import query_maximum_memory_bytes
    from evalplus.eval.utils import reliability_guard, swallow_io, time_limit

    os.chdir(directory)
    reliability_guard(maximum_memory_bytes=query_maximum_memory_bytes())
    namespace = {}
    current = None
    try:
        with swallow_io():
            exec(code, namespace)
        if entry_point not in namespace:
            diagnostic = {"exception": f"Entry point {entry_point} is missing."}
        else:
            function = namespace[entry_point]
            for current, (arguments, seconds) in enumerate(zip(inputs, limits, strict=True)):
                with time_limit(seconds), swallow_io():
                    output = function(*arguments)
            diagnostic = {"actual": feedback_repr(output)}
    except BaseException as error:
        message = exception_text(error)
        if current is not None and current < len(inputs) - 1:
            message = bounded_text(f"Replay stopped before the reported failing case: {message}")
        diagnostic = {"exception": message}
    if current is None:
        diagnostic["stage"] = "module_load"
    response.value = json_text(diagnostic).encode("utf-8")


def replay_failure(code: str, scope: dict, index: int) -> dict:
    from evalplus.config import DEFAULT_GT_TIME_LIMIT_FACTOR, DEFAULT_MIN_TIME_LIMIT

    inputs = decode(scope["inputs"][:index + 1])
    limits = [
        max(DEFAULT_MIN_TIME_LIMIT, DEFAULT_GT_TIME_LIMIT_FACTOR * seconds)
        for seconds in scope["ref_time"][:index + 1]
    ]
    context = multiprocessing.get_context("spawn")
    response = context.RawArray("c", FEEDBACK_BYTES)
    # Send only bounded JSON from the child. Candidate return values stay in the child.
    with tempfile.TemporaryDirectory() as directory:
        child = context.Process(
            target=replay_in_child,
            args=(code, scope["entry_point"], inputs, limits, directory, response),
        )
        with closing(child):
            child.start()
            try:
                child.join(timeout=min(60, sum(limits)) + 2)
                timed_out = child.is_alive()
            finally:
                if child.is_alive():
                    child.kill()
                child.join()
    if timed_out:
        return {"exception": "Timeout: diagnostic replay exceeded its wall-time limit."}

    try:
        diagnostic = json.loads(response.value)
    except (UnicodeError, ValueError):
        diagnostic = {}
    for field in ("actual", "exception"):
        if isinstance(diagnostic, dict) and isinstance(diagnostic.get(field), str):
            result = {field: bounded_text(diagnostic[field])}
            if diagnostic.get("stage") == "module_load":
                result["stage"] = "module_load"
            return result
    return {"exception": "Diagnostic replay ended before a result was available."}


def base(payload: dict) -> dict:
    from evalplus.eval._special_oracle import MBPP_OUTPUT_NOT_NONE_TASKS

    code, scope = payload["code"], payload["case"]
    status, details = check_scope(code, scope)
    feedback = None
    if status != "pass" and scope["inputs"]:
        index = next((i for i, passed in enumerate(details) if not passed), len(details))
        if index < len(scope["inputs"]):
            expected = feedback_repr(decode(scope["expected"][index]))
            if scope.get("benchmark", "mbpp") == "mbpp" and scope["entry_point"] in MBPP_OUTPUT_NOT_NONE_TASKS:
                expected += " (the oracle compares a boolean return directly or checks for a non-None result)"
            feedback = replay_failure(code, scope, index)
            if feedback.get("stage") != "module_load":
                feedback = {
                    "input": feedback_repr(decode(scope["inputs"][index])),
                    "expected": expected,
                    **feedback,
                }
    return {"status": status, "feedback": feedback}


def score(payload: dict, *, low_copy: bool = False) -> dict:
    code = payload["code"]
    base_status, _ = check_scope(code, payload["base"])
    decode_plus = decode_lists_in_place if low_copy else decode
    plus_status, _ = check_scope(code, payload["plus"], decode_value=decode_plus)
    return {"base_status": base_status, "plus_status": plus_status}


@contextmanager
def quiet_stdio():
    # Suppress native writes in the child as well as Python print calls.
    sys.stdout.flush()
    sys.stderr.flush()
    with open(os.devnull, "wb") as sink:
        saved_stdout, saved_stderr = os.dup(1), os.dup(2)
        try:
            os.dup2(sink.fileno(), 1)
            os.dup2(sink.fileno(), 2)
            yield
        finally:
            sys.stdout.flush()
            sys.stderr.flush()
            os.dup2(saved_stdout, 1)
            os.dup2(saved_stderr, 2)
            os.close(saved_stdout)
            os.close(saved_stderr)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=("prepare", "base", "score"))
    parser.add_argument("--low-copy", action="store_true")
    args = parser.parse_args()
    if args.low_copy and args.operation != "score":
        parser.error("--low-copy is only valid for scoring")
    if sys.platform != "linux" or not Path("/.dockerenv").is_file():
        raise RuntimeError("The EvalPlus worker requires the project's Linux Docker image.")
    payload = json.load(sys.stdin)
    multiprocessing.set_start_method("fork" if args.low_copy else "spawn")
    operations = {"prepare": prepare, "base": base, "score": score}
    with quiet_stdio():
        scope = payload.get("case", payload.get("base", {}))
        if scope.get("benchmark") in ("livecodebench", "bigcodebench-hard", "mbpp-original"):
            from code_repair.hard_worker import run

            response = run(payload)
        else:
            response = score(payload, low_copy=True) if args.low_copy else operations[args.operation](payload)
    print(json_text(response))


if __name__ == "__main__":
    main()
