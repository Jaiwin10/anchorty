"""The real server and worker processes: a worker that dies is replaced, and none outlives its server."""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]


def _until(check, seconds: float = 20):  # noqa: ANN001, ANN202
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if found := check():
            return found
        time.sleep(0.1)
    raise AssertionError("timed out")


def _workers(server: int) -> list[int]:
    out = subprocess.run(["ps", "-ww", "-eo", "pid,args"], capture_output=True, text=True, check=True).stdout
    return [int(line.split()[0]) for line in out.splitlines() if line.rstrip().endswith(f"worker --parent {server}")]


@pytest.mark.parametrize("ending", [signal.SIGTERM, signal.SIGKILL])
def test_worker_is_replaced_and_ends_with_its_server(tmp_path, ending):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "ANCHORTY_DATA_DIR": str(tmp_path), "ANCHORTY_EMBEDDER": "hashing", "ANCHORTY_VECTOR_BACKEND": "numpy",
           "ANCHORTY_PUBLIC_URL": f"http://localhost:{port}"}
    server = subprocess.Popen([sys.executable, "-m", "anchorty.cli", "serve", "--port", str(port)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        def healthy() -> bool:
            try:
                return httpx.get(f"http://127.0.0.1:{port}/api/v1/health", timeout=2).status_code == 200
            except httpx.HTTPError:
                return False

        _until(healthy)
        [first] = _until(lambda: _workers(server.pid))
        os.kill(first, signal.SIGKILL)
        _until(lambda: [w for w in _workers(server.pid) if w != first])
        server.send_signal(ending)
        server.wait(20)
        _until(lambda: not _workers(server.pid))
    finally:
        for pid in [*_workers(server.pid), *([server.pid] if server.poll() is None else [])]:
            os.kill(pid, signal.SIGKILL)
