import unittest
from types import SimpleNamespace

from code_repair.reproduce import final_answer, assertions, initial_messages, trajectory


class PaperTests(unittest.TestCase):
    def setUp(self):
        self.messages = initial_messages({"text": "increment", "test_list": ["assert f(0)==1", "SECRET"]})
        self.calls = []

    def ask(self, history, turn, phase, temperature):
        self.calls.append((history, turn, phase, temperature))
        return "good" if phase == "repair" else "bad"

    def check(self, code):
        return {"status": "pass" if code == "good" else "fail", "feedback": {"actual": 17}}

    def test_thinking_boundary(self):
        reply = SimpleNamespace(text="draft</think> final", finish_reason="stop")
        self.assertEqual(final_answer(reply, True), "final")
        self.assertEqual(final_answer(reply, False), reply.text)
        reply.text = "incomplete"
        with self.assertRaises(ValueError):
            final_answer(reply, True)
        reply.finish_reason = "length"
        self.assertEqual(final_answer(reply, True), "")

    def test_success_falls_back_once(self):
        self.assertEqual(trajectory("unit", self.messages, "good", self.ask, self.check), "good")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][2], "verify")

    def test_explanation_and_history(self):
        self.assertEqual(trajectory("explain", self.messages, "bad", self.ask, self.check), "good")
        self.assertEqual([r[2] for r in self.calls], ["explain", "repair", "explain", "verify"])
        self.assertEqual([len(r[0]) for r in self.calls], [4, 6, 8, 10])
        self.assertNotIn("SECRET", str(self.calls))
        self.assertIn("17", str(self.calls))
        self.assertTrue(all(r[3] == 0 for r in self.calls))

    def test_simple_feedback_and_limit(self):
        trajectory("simple", self.messages, "bad", self.ask, lambda code: self.check("bad"))
        self.assertEqual(len(self.calls), 10)
        self.assertNotIn("17", str(self.calls))

    def test_refine_history_without_tests(self):
        trajectory("refine", self.messages, "bad", self.ask, None)
        self.assertEqual([len(r[0]) for r in self.calls], [4, 6, 8, 10, 12, 14])
        self.assertTrue(all(r[3] == 0.7 for r in self.calls))

    def test_load_error_does_not_report_a_test_failure(self):
        def check(code):
            return {"status": "fail", "feedback": {"stage": "module_load", "exception": "SyntaxError"}}

        trajectory("unit", self.messages, "bad", self.ask, check)
        instruction = self.calls[0][0][-1]["content"]
        self.assertIn("before the test ran", instruction)
        self.assertNotIn("supplied test failed", instruction)

    def test_assertion_diagnostics(self):
        scope = {"setup": "x = f(0)", "tests": ["assert f(x)==3"]}
        self.assertEqual(assertions("def f(x): return x+1", scope)["actual"], "2")
        self.assertEqual(assertions("assert False", scope)["stage"], "module_load")
