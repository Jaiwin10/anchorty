"""Per-run context (run id, stage, token budget) carried implicitly to every LLM call via contextvars."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field


@dataclass
class RunContext:
    run_id: str | None = None
    stage: str = "adhoc"
    token_budget: int | None = None
    tokens_used: int = 0
    calls: int = 0
    cached_calls: int = 0
    fallback_used: bool = False
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def add_usage(self, tokens: int, cached: bool) -> None:
        with self._lock:
            self.calls += 1
            if cached:
                self.cached_calls += 1
            else:
                self.tokens_used += tokens

    @property
    def budget_remaining(self) -> int | None:
        if self.token_budget is None:
            return None
        return max(0, self.token_budget - self.tokens_used)


_CURRENT: ContextVar[RunContext | None] = ContextVar("anchorty_run", default=None)


def current_run() -> RunContext:
    ctx = _CURRENT.get()
    if ctx is None:
        ctx = RunContext()
        _CURRENT.set(ctx)
    return ctx


@contextmanager
def run_scope(ctx: RunContext) -> Iterator[RunContext]:
    token = _CURRENT.set(ctx)
    try:
        yield ctx
    finally:
        _CURRENT.reset(token)


@contextmanager
def stage(name: str) -> Iterator[RunContext]:
    ctx = current_run()
    previous = ctx.stage
    ctx.stage = name
    try:
        yield ctx
    finally:
        ctx.stage = previous
