"""Feedback-only MBPP adaptation of Self-Refine. No executor or answer key."""
from dataclasses import dataclass

from code_repair.llm import CODE_BLOCK

ATTEMPTS = 4
VERSION = "mbpp-feedback-stop-v1"

FEEDBACK = """Review the current Python solution against the original task and its example.
Check the required interface, return value, and edge cases. Ignore style and speed.
If you find no concrete correctness defect, respond with the single word STOP.
Otherwise start with REVISE: and explain a specific defect, a counterexample when possible,
and an actionable fix. A missing program needs a complete solution. Do not rewrite it yet.

Examples of review decisions (illustrative only):
Task: Add two to x. Solution: def add_two(x): return x + 2
Review: STOP
Task: Duplicate a string s. Solution: def twice(s): return s
Review: REVISE: For 'ab' this returns 'ab' instead of 'abab'. Return s + s.

Now review only the latest solution to the original task. Reply STOP or REVISE: <feedback>."""

REVISE = """Revise the current program using the latest feedback. Keep the required function name,
parameters and correct behavior. Return the entire solution in exactly one Python code block.
Omit tests and commentary. If the program was missing, write it from scratch.

Example 1: def twice(s): return s
Feedback: REVISE: The result should contain two copies. Return s + s.
Revision:
```python
def twice(s):
    return s + s
```
Example 2: def below_zero(x): return x <= 0
Feedback: REVISE: Zero is not negative. Use strict comparison.
Revision:
```python
def below_zero(x):
    return x < 0
```
Now return the revised code for the original task only."""


@dataclass(frozen=True)
class Decision:
    code: str
    reason: str
    revisions: int


def refine(messages, initial, current, ask):
    history = [*messages, {"role": "assistant", "content": initial}]

    def follow(prompt, turn, phase):
        history.append({"role": "user", "content": prompt})
        answer = ask(list(history), turn, phase, 0.0)
        history.append({"role": "assistant", "content": answer})
        return answer.strip()

    for turn in range(1, ATTEMPTS + 1):
        feedback = follow(FEEDBACK, turn, "feedback")
        if feedback.upper() == "STOP":
            return Decision(current, "stop", turn - 1)
        if not feedback:
            return Decision(current, "empty_feedback", turn - 1)
        label, _, suggestion = feedback.partition(":")
        if label.strip().upper() != "REVISE" or not suggestion.strip():
            return Decision(current, "invalid_feedback", turn - 1)
        if turn == ATTEMPTS:
            return Decision(current, "limit", turn - 1)
        answer = follow(REVISE, turn, "revise")
        blocks = CODE_BLOCK.findall(answer)
        if not answer:
            return Decision(current, "empty_revision", turn - 1)
        if len(blocks) != 1 or not blocks[0].strip():
            return Decision(current, "invalid_revision", turn - 1)
        # Formatting only. A well-framed but incorrect or syntactically broken
        # program replaces the prior one, even if the prior one was correct.
        current = blocks[0].strip()
    raise AssertionError("Unreachable attempt count")
