import json
import subprocess
from uuid import uuid4

from code_repair.store import json_text


def docker_command(*arguments: str, **kwargs):
    try:
        return subprocess.run(["docker", *arguments], capture_output=True, check=False, **kwargs)
    except FileNotFoundError as exc:
        raise RuntimeError("Docker CLI is required. Use a running Linux Docker engine.") from exc


class DockerWorker:
    def __init__(self, settings: dict):
        self.settings = settings
        image = settings["image"]
        try:
            result = docker_command("image", "inspect", "--format", "{{.Id}}", image, timeout=15)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("Docker image inspection timed out. Check the Docker engine.") from exc
        if result.returncode != 0:
            message = result.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"Cannot inspect sandbox image {image}: {message}")
        self.image_id = result.stdout.decode("utf-8").strip()

    def call(self, operation: str, payload: dict) -> dict:
        name = f"code-repair-{uuid4().hex}"
        memory = f"{self.settings['memory_mb']}m"
        timeout_key = "prepare_timeout_seconds" if operation == "prepare" else "candidate_timeout_seconds"
        command = (
            "run", "--rm", "--name", name, "--pull", "never", "--network", "none",
            "--ipc", "private", "--cpus", str(self.settings["cpus"]), "--memory", memory,
            "--memory-swap", memory, "--pids-limit", str(self.settings["pids_limit"]),
            "--read-only", "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,size=128m,mode=1777",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "65532:65532",
            "-i", self.image_id, operation,
        )
        # The official raw archive uses Python JSON's non-finite float extensions.
        # Prepared numeric values use the typed codec for subsequent strict JSON requests.
        if operation == "prepare":
            wire_payload = json.dumps(payload, ensure_ascii=False, allow_nan=True)
        else:
            wire_payload = json_text(payload)
        try:
            result = docker_command(*command, input=wire_payload.encode("utf-8"), timeout=self.settings[timeout_key])
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
            try:
                docker_command("rm", "-f", name, timeout=10)
            except (RuntimeError, subprocess.TimeoutExpired):
                pass
            if isinstance(exc, KeyboardInterrupt):
                raise
            raise RuntimeError(f"Sandbox infrastructure timed out during {operation}. Resume after checking Docker.") from exc
        if result.returncode != 0:
            message = result.stderr.decode("utf-8", errors="replace").strip()[-1500:]
            raise RuntimeError(f"Sandbox worker failed during {operation} (exit {result.returncode}): {message}")
        try:
            response = json.loads(result.stdout)
        except (ValueError, UnicodeError) as exc:
            raise RuntimeError(f"Sandbox returned an invalid {operation} response.") from exc
        if not isinstance(response, dict):
            raise RuntimeError(f"Sandbox returned an invalid {operation} response.")
        return response
