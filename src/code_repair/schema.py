from dataclasses import dataclass
from hashlib import sha256


METHODS = ("B0", "B1", "M1", "M2")
ROUNDS = 2


@dataclass(frozen=True)
class Task:
    task_id: str
    prompt: str
    entry_point: str


@dataclass(frozen=True)
class Candidate:
    code: str
    extraction_issue: str | None = None

    @property
    def digest(self) -> str:
        return sha256(self.code.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Reply:
    text: str
    prompt_tokens: int
    completion_tokens: int
    finish_reason: str | None
    model: str
    elapsed_seconds: float
