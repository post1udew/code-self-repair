"""Run one scope per disposable child inside the isolated Docker worker."""
import base64
import io
import json
import multiprocessing
import os
import pickle
import sys
import tempfile
import unittest
import zlib
from contextlib import redirect_stdout
from decimal import Decimal, InvalidOperation

from code_repair.hard import BIG


class StringReader(pickle.Unpickler):
    def find_class(self, module, name):
        raise ValueError("Only serialized test strings are supported")


def unpack(value):
    if not value.lstrip().startswith("["):
        raw = zlib.decompress(base64.b64decode(value))
        value = StringReader(io.BytesIO(raw)).load()
    tests = json.loads(value)
    if not tests:
        raise ValueError("Empty hidden suite")
    return tests


def matches(actual, expected):
    left = actual.strip().splitlines()
    right = expected.strip().splitlines()
    if len(left) != len(right):
        return False
    for a, b in zip(left, right):
        if a.strip() == b.strip():
            continue
        try:
            if list(map(Decimal, a.split())) != list(map(Decimal, b.split())):
                return False
        except InvalidOperation:
            return False
    return True


def live(code, scope, tests):
    if not tests:
        return None
    program = compile(code, "<solution>", "exec")
    method = scope["method"]
    if method:
        namespace = {"__name__": "solution"}
        exec("from typing import *", namespace)
        exec(program, namespace)
        function = getattr(namespace["Solution"](), method) if "Solution" in namespace else namespace[method]
    for case in tests:
        data, expected = case["input"], case["output"]
        try:
            if method:
                actual = function(*(json.loads(line) for line in data.splitlines()))
                if isinstance(actual, tuple):
                    actual = list(actual)
                passed = actual == json.loads(expected)
            else:
                sys.stdin = io.TextIOWrapper(io.BytesIO(data.encode()))
                output = io.StringIO()
                with redirect_stdout(output):
                    try:
                        exec(program, {"__name__": "__main__"})
                    except SystemExit as error:
                        if error.code:
                            raise
                actual = output.getvalue()
                passed = matches(actual, expected)
            if not passed:
                return {"input": data[:400], "expected": expected[:400], "actual": str(actual)[:400]}
        except BaseException as error:
            return {"input": data[:400], "expected": expected[:400], "exception": repr(error)[:400]}
    return None


def big(code, scope):
    # Python 3.12 removed this alias used in the published test suite.
    unittest.TestCase.assertAlmostEquals = unittest.TestCase.assertAlmostEqual
    namespace = {"__name__": "__main__"}
    exec(compile(code, "<solution>", "exec"), namespace)
    exec(compile(scope["source"], "<tests>", "exec"), namespace)
    suite = unittest.TestSuite(namespace["TestCases"](name) for name in scope["methods"])
    result = unittest.TestResult()
    result.failfast = True
    suite.run(result)
    if result.errors or result.failures:
        test, reason = (result.errors + result.failures)[0]
        return {"test": str(test)[:120], "exception": reason[-700:]}
    if result.skipped or result.testsRun != len(scope["methods"]) or not result.wasSuccessful():
        return {"exception": "Incomplete test suite"}
    return None


def execute(code, scope, tests, directory, response):
    os.chdir(directory)
    os.environ.update(HOME=directory, MPLBACKEND="Agg", NUMBA_CACHE_DIR=directory)
    try:
        if scope["benchmark"] == "mbpp-original":
            from code_repair.reproduce import assertions

            failure = assertions(code, scope)
        elif scope["benchmark"] == BIG:
            failure = big(code, scope)
        else:
            failure = live(code, scope, tests)
    except BaseException as error:
        failure = {"exception": repr(error)[:700]}
    response.value = json.dumps(failure).encode()


def check(code, scope):
    tests = unpack(scope["packed"]) if "packed" in scope else scope.get("tests")
    context = multiprocessing.get_context("fork")
    response = context.RawArray("c", 32768)
    with tempfile.TemporaryDirectory() as directory:
        child = context.Process(target=execute, args=(code, scope, tests, directory, response))
        child.start()
        child.join(55)
        if child.is_alive():
            child.kill()
            child.join()
            return "timeout", {"exception": "Suite timed out"}
        if child.exitcode or not response.value:
            return "fail", {"exception": "Candidate process exited early"}
        failure = json.loads(response.value)
        return ("pass" if failure is None else "fail"), failure


def run(payload):
    if "case" in payload:
        status, feedback = check(payload["code"], payload["case"])
        return {"status": status, "feedback": feedback}
    result = {}
    for name in ("base", "plus"):
        status, feedback = check(payload["code"], payload[name])
        result[name + "_status"] = status
        if payload.get("reference") and feedback:
            result[name + "_error"] = feedback
    return result
