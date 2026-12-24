"""Starting the hosted service: the web process, and beside it a worker process that is restarted if it dies."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading

from anchorty.server.config import ServerSettings
from anchorty.server.service import Service, build_service, seed_examples
from anchorty.server.worker import Worker
from anchorty.utils.logging import get_logger

log = get_logger("server.run")


def check_ready(service: Service) -> None:
    cfg: ServerSettings = service.config
    if cfg.free_builds_per_day or cfg.free_chats_per_day:
        s = service.settings
        if s.llm_provider != "ollama" and not getattr(s, f"{s.llm_provider}_api_key"):
            raise RuntimeError(f"Free builds or chats are switched on, but there is no {s.llm_provider} key to pay for them.")


def run_worker() -> int:
    service = build_service()
    worker = Worker(service)
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: worker.stop())
    log.info("Worker %s started", worker.name)
    worker.run()
    service.db.release_jobs(worker.name)  # the next worker continues them at once instead of waiting for the lease to run out
    log.info("Worker stopped; unfinished builds continue on the next one")
    sys.stdout.flush()
    os._exit(0)  # builds in flight are safe to cut off: everything finished is on disk


def _keep_worker_running(stop: threading.Event) -> None:
    delay = 1.0
    while not stop.is_set():
        child = subprocess.Popen([sys.executable, "-m", "anchorty.cli", "worker"])
        while child.poll() is None and not stop.wait(0.5):
            pass
        if stop.is_set():
            child.terminate()
            try:
                child.wait(10)
            except subprocess.TimeoutExpired:
                child.kill()
            return
        log.warning("The worker ended (exit code %s); starting another in %.0fs", child.returncode, delay)
        stop.wait(delay)
        delay = min(delay * 2, 60)


def serve(host: str, port: int, with_worker: bool = True) -> int:
    import uvicorn

    from anchorty.server.app import create_app

    service = build_service()
    check_ready(service)
    seed_examples(service)
    stop = threading.Event()
    keeper = threading.Thread(target=_keep_worker_running, args=(stop,), daemon=True)
    if with_worker:
        keeper.start()
    try:
        # one process: request limits and loaded agents live in its memory. Forwarded headers are handled by ANCHORTY_TRUSTED_PROXIES.
        uvicorn.run(create_app(service), host=host, port=port, proxy_headers=False, server_header=False, timeout_graceful_shutdown=5)
    finally:
        stop.set()
        if with_worker:
            keeper.join(15)
    return 0
