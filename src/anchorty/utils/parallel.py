"""Ordered parallel map that carries the run context (budget, stage, pinned models) into every worker thread."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
from contextvars import copy_context
from typing import TypeVar

from anchorty.llm.context import current_run

T = TypeVar("T")
R = TypeVar("R")


def parallel_map(fn: Callable[[T], R], items: Sequence[T], workers: int) -> list[R]:
    """`[fn(x) for x in items]`, several at a time. The first error cancels what has not started and is re-raised
    once running calls have finished, so work that was already paid for can still be saved by `fn`."""
    if workers <= 1 or len(items) <= 1:
        return [fn(x) for x in items]
    current_run()  # make sure a context exists, so every worker shares it instead of creating its own
    with ThreadPoolExecutor(max_workers=min(workers, len(items)), thread_name_prefix="anchorty-work") as pool:
        futures = [pool.submit(copy_context().run, fn, x) for x in items]
        wait(futures, return_when=FIRST_EXCEPTION)
        if any(f.done() and not f.cancelled() and f.exception() for f in futures):
            for f in futures:
                f.cancel()
    for f in futures:
        if not f.cancelled() and (exc := f.exception()):
            raise exc
    return [f.result() for f in futures]
