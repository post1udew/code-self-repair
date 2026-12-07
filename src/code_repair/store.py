import json
import sqlite3
import tempfile
from pathlib import Path


def json_text(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def write_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(value)
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def write_json(path: Path, value) -> None:
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n")


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_jsonl(path: Path, records) -> None:
    write_text(path, "".join(json_text(record) + "\n" for record in records))


class RunStore:
    """Persist each completed operation and reserve a run directory for one process."""

    def __init__(self, path: Path):
        self.path = path

    def __enter__(self):
        self.path.mkdir(parents=True, exist_ok=True)
        self.lock = sqlite3.connect(self.path / "lock.sqlite3", timeout=0)
        try:
            self.lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            self.lock.close()
            if "locked" in str(exc):
                raise RuntimeError(f"Another process is using {self.path}.") from exc
            raise
        try:
            self.db = sqlite3.connect(self.path / "run.sqlite3")
            with self.db:
                self.db.execute(
                    "CREATE TABLE IF NOT EXISTS records "
                    "(kind TEXT, key TEXT, value TEXT NOT NULL, PRIMARY KEY (kind, key))"
                )
        except BaseException:
            self.lock.close()
            if hasattr(self, "db"):
                self.db.close()
            raise
        return self

    def __exit__(self, *_):
        self.db.close()
        self.lock.close()

    def get(self, kind: str, *key):
        row = self.db.execute(
            "SELECT value FROM records WHERE kind = ? AND key = ?", (kind, json_text(key))
        ).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, kind: str, key: tuple, value) -> None:
        with self.db:
            self.db.execute("INSERT INTO records VALUES (?, ?, ?)", (kind, json_text(key), json_text(value)))

    def records(self, kind: str):
        for (value,) in self.db.execute("SELECT value FROM records WHERE kind = ? ORDER BY key", (kind,)):
            yield json.loads(value)
