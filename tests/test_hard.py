import base64
import json
import pickle
import unittest
import zlib

from code_repair.hard import split_tests
from code_repair.hard_worker import big, live, matches, unpack
from code_repair.llm import extract_code


class HardTests(unittest.TestCase):
    def test_test_isolation(self):
        source = """import unittest
class TestCases(unittest.TestCase):
    def setUp(self):
        self.x = 10
    def test_b(self):
        self.assertEqual(f(self.x), 11)
    def test_a(self):
        self.assertEqual(f(0), 0)
"""
        public, hidden = split_tests(source)
        self.assertNotIn("test_b", public["source"])
        self.assertNotIn("test_a", hidden["source"])
        self.assertIsNone(big("def f(x): return x", public))
        self.assertIn("exception", big("def f(x): return x", hidden))

    def test_interfaces(self):
        solution = "class Solution:\n    def add(self,a,b): return a+b"
        self.assertIsNone(extract_code(solution, "Solution.add").extraction_issue)
        tests = [{"input": "1\n2", "output": "3"}]
        self.assertIsNone(live(solution, {"method": "add"}, tests))
        self.assertIsNone(live("print(int(input())+int(input()))", {"method": None}, tests))
        self.assertTrue(matches("3.0\n", "3"))
        self.assertFalse(matches("1\n2", "1 2"))

    def test_packed_tests(self):
        cases = [{"input": "1", "output": "2"}]
        encoded = base64.b64encode(zlib.compress(pickle.dumps(json.dumps(cases)))).decode()
        self.assertEqual(unpack(encoded), cases)
        with self.assertRaises(ValueError):
            unpack(base64.b64encode(zlib.compress(pickle.dumps(print))).decode())
