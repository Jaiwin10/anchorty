"""Starting the hosted service: the web process, and beside it a worker process that is restarted if it dies."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time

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


def _stop_with_parent(worker: Worker, parent: int) -> None:
    """A server that was killed cannot take its worker with it, so the worker watches for that itself."""
    while os.getppid() == parent:
        time.sleep(1)
    log.warning("The server is gone; stopping its worker")
    worker.stop()


def run_worker(parent: int | None = None) -> int:
    service = build_service()
    worker = Worker(service)
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: worker.stop())
    if parent is not None:
        threading.Thread(target=_stop_with_parent, args=(worker, parent), daemon=True).start()
    log.info("Worker %s started", worker.name)
    worker.run()
    service.db.release_jobs(worker.name)  # the next worker continues them at once instead of waiting for the lease to run out
    log.info("Worker stopped; unfinished builds continue on the next one")
    sys.stdout.flush()
    os._exit(0)  # builds in flight are safe to cut off: everything finished is on disk


def _keep_worker_running(stop: threading.Event) -> None:
    delay = 1.0
    while not stop.is_set():
        child = subprocess.Popen([sys.executable, "-m", "anchorty.cli", "worker", "--parent", str(os.getpid())])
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
    # uvicorn repeats the signal once it has shut down, which by default would end this process before the worker is told
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    if with_worker:
        keeper.start()
    try:
        # one process: request limits and loaded agents live in its memory. Forwarded headers are handled by ANCHORTY_TRUSTED_PROXIES.
        if service.config.secure and not (service.config.operator_name and service.config.operator_contact):
            log.warning("ANCHORTY_OPERATOR_NAME and ANCHORTY_OPERATOR_CONTACT are not set: /privacy and /terms cannot say who runs this site")
        uvicorn.run(create_app(service), host=host, port=port, proxy_headers=False, server_header=False, timeout_graceful_shutdown=5)
    finally:
        stop.set()
        if with_worker:
            keeper.join(15)
    return 0
