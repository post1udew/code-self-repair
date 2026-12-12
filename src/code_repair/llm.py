import ast
import json
import os
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from code_repair.schema import Candidate, Reply


CODE_BLOCK = re.compile(r"^[ \t]*```(?:python|py)?[ \t]*\r?\n(.*?)^[ \t]*```[ \t]*\r?$", re.I | re.M | re.S)


def extract_code(text: str, entry_point: str) -> Candidate:
    blocks = CODE_BLOCK.findall(text)
    fallback = Candidate((blocks[0] if blocks else text).strip(), "could not extract Python code")
    for index, source in enumerate([*blocks, text]):
        source = source.strip()
        if not source:
            continue
        try:
            tree = ast.parse(source)
            compile(tree, "<solution>", "exec")
        except (SyntaxError, ValueError) as exc:
            if index == 0:
                fallback = Candidate(source, getattr(exc, "msg", str(exc)))
            continue
        if entry_point == "<stdin>" and tree.body:
            return Candidate(source)
        if entry_point.startswith("Solution."):
            method = entry_point.split(".")[1]
            if any(isinstance(node, ast.ClassDef) and node.name == "Solution"
                   and any(isinstance(item, ast.FunctionDef) and item.name == method for item in node.body)
                   for node in tree.body):
                return Candidate(source)
        if any(isinstance(node, ast.FunctionDef) and node.name == entry_point for node in tree.body):
            return Candidate(source)
        if index == 0:
            fallback = Candidate(source, f"expected a top-level function named {entry_point}")
    return fallback


class ChatClient:
    def __init__(self, settings: dict):
        self.model = settings["name"]
        self.url = settings["base_url"].rstrip("/") + "/chat/completions"
        self.timeout = settings["request_timeout_seconds"]
        self.api_key = os.environ.get("CODE_REPAIR_API_KEY")

    def complete(self, prompt: str | list[dict], *, max_tokens: int, temperature: float, top_p: float, seed: int) -> Reply:
        payload = {
            "model": self.model,
            "messages": prompt if isinstance(prompt, list) else [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
            "temperature": temperature,
            "top_p": top_p,
            "seed": seed,
            "n": 1,
            "stream": False,
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = Request(self.url, data=json.dumps(payload).encode("utf-8"), headers=headers)
        started = time.monotonic()
        try:
            with urlopen(request, timeout=self.timeout) as response:
                result = json.load(response)
        except HTTPError as exc:
            raise RuntimeError(f"Model server returned HTTP {exc.code}. Check the server and resume the run.") from exc
        except (URLError, TimeoutError) as exc:
            raise RuntimeError("Model server could not complete the request. Check the server and resume the run.") from exc

        try:
            choice = result["choices"][0]
            content = choice["message"]["content"]
            prompt_tokens = result["usage"]["prompt_tokens"]
            completion_tokens = result["usage"]["completion_tokens"]
            if not isinstance(content, str) or any(
                type(count) is not int or count < 0 for count in (prompt_tokens, completion_tokens)
            ):
                raise ValueError("invalid completion or usage")
            return Reply(
                content, prompt_tokens, completion_tokens, choice.get("finish_reason"),
                result["model"], time.monotonic() - started,
            )
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise RuntimeError("Model response must contain a text completion and token usage.") from exc
