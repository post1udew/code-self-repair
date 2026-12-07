import json
import math
import os
import sys
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from code_repair import worker
from code_repair.values import decode, encode


class WorkerTests(unittest.TestCase):
    def test_oracle_transport_preserves_counter_equality(self):
        expected = Counter({(1, 2): 4})
        recovered = decode(json.loads(json.dumps(encode(expected))))
        self.assertIsInstance(recovered, Counter)
        self.assertEqual(Counter({(1, 2): 4, (3, 4): 0}), recovered)

    def test_prepare_uses_official_loader_and_preserves_types(self):
        problem = {
            "task_id": "Mbpp/123",
            "prompt": "def check_str(value):\n",
            "canonical_solution": "    return value\n",
            "entry_point": "check_str",
            "atol": 0.0,
            "base_input": [[[1, 2]]],
            "plus_input": [[-math.inf]],
        }
        typed_base = [[(1, 2)]]

        def load(*, version):
            self.assertEqual(version, "v0.2.0")
            path = Path(os.environ["MBPP_OVERRIDE_PATH"])
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), problem)
            return {problem["task_id"]: {**problem, "base_input": typed_base}}

        reference = Mock(side_effect=[([True], [0.1]), ([False], [0.2])])
        modules = {
            "evalplus.data": SimpleNamespace(get_mbpp_plus=load),
            "evalplus.eval._special_oracle": SimpleNamespace(MBPP_OUTPUT_NOT_NONE_TASKS=["check_str"]),
            "evalplus.gen.util": SimpleNamespace(trusted_exec=reference),
        }
        with patch.dict(sys.modules, modules), patch.dict(os.environ):
            prepared = worker.prepare({"problems": [problem]})

        base = prepared["base"]["Mbpp/123"]
        plus = prepared["plus"]["Mbpp/123"]
        self.assertEqual(decode(base["inputs"]), typed_base)
        self.assertEqual(decode(plus["inputs"]), [[-math.inf]])
        self.assertEqual((decode(base["expected"]), plus["ref_time"]), ([True], [0.2]))
        reference.assert_any_call(
            problem["prompt"] + problem["canonical_solution"], typed_base, "check_str",
            record_time=True, output_not_none=True,
        )

    def test_base_replays_first_failure_and_score_only_returns_statuses(self):
        base = {
            "entry_point": "f", "atol": 0, "inputs": encode([[(1, 2)], [3]]),
            "expected": encode([None, 6]), "ref_time": [0.1, 0.2],
        }
        plus = {
            "entry_point": "f", "atol": 0, "inputs": [[10]], "expected": [20], "ref_time": [0.3],
        }
        check = Mock(side_effect=[("fail", [True, False]), ("fail", [True, False]), ("pass", [True])])
        modules = {
            "evalplus.eval": SimpleNamespace(untrusted_check=check),
            "evalplus.eval._special_oracle": SimpleNamespace(MBPP_OUTPUT_NOT_NONE_TASKS=[]),
        }
        with patch.dict(sys.modules, modules), patch.object(
            worker, "replay_failure", return_value={"actual": "9"},
        ) as replay:
            result = worker.base({"case": base, "code": "candidate"})
            scores = worker.score({"base": base, "plus": plus, "code": "candidate"})

        replay.assert_called_once_with("candidate", base, 1)
        self.assertEqual(result, {
            "status": "fail", "feedback": {"input": "[3]", "expected": "6", "actual": "9"},
        })
        self.assertEqual(scores, {"base_status": "fail", "plus_status": "pass"})
        self.assertEqual(check.call_args_list[0], check.call_args_list[1])
        check.assert_any_call(
            "mbpp", "candidate", [[(1, 2)], [3]], "f",
            expected=[None, 6], atol=0, ref_time=[0.1, 0.2], fast_check=True,
        )


if __name__ == "__main__":
    unittest.main()
