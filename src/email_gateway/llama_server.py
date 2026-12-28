import json
import os
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from typing import IO

BINARY = os.environ.get("LLAMA_SERVER", "llama-server")
CONTEXT_TOKENS = 8192
STARTUP_SECONDS = 300


class ServerError(Exception):
    pass


@contextmanager
def running(model_path: str, threads: int | None = None, gpu: bool = False) -> Iterator[str]:
    """Runs llama-server for one model on a free localhost port and yields its base URL."""
    port = _free_port()
    command = [
        BINARY, "--model", model_path, "--host", "127.0.0.1", "--port", str(port),
        "--ctx-size", str(CONTEXT_TOKENS), "--parallel", "1", "--no-webui",
        "--reasoning", "off", "--gpu-layers", "99" if gpu else "0", "--no-repack",
    ]  # fmt: skip
    if threads:
        command += ["--threads", str(threads)]
    url = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryFile() as log:
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=log)
        try:
            _wait_until_ready(process, url, log)
            yield url
        finally:
            process.terminate()
            process.wait()


def post(url: str, path: str, body: dict, timeout: float = 600) -> dict:
    request = urllib.request.Request(
        url + path, json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_until_ready(process: subprocess.Popen, url: str, log: IO[bytes]) -> None:
    deadline = time.monotonic() + STARTUP_SECONDS
    while time.monotonic() < deadline:
        if process.poll() is not None:
            log.seek(0)
            raise ServerError(f"llama-server exited: {log.read().decode()[-2000:]}")
        try:
            with urllib.request.urlopen(f"{url}/health", timeout=2) as response:
                if json.load(response)["status"] == "ok":
                    return
        except (urllib.error.URLError, ConnectionError):
            pass
        time.sleep(0.5)
    raise ServerError("llama-server did not become ready")
