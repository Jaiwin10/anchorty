"""Per-run context (run id, stage, token budget) carried implicitly to every LLM call via contextvars."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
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
    # Roles that must be served by one model for the rest of the run. Scores from a mix of models are not comparable,
    # so once a pinned role has been answered, its model is never swapped: losing it stops the run instead.
    pin_roles: set[str] = field(default_factory=set)
    pins: dict[str, tuple[str, str]] = field(default_factory=dict)
    should_stop: Callable[[], bool] | None = None  # asked before every model call
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def add_usage(self, tokens: int, cached: bool) -> None:
        with self._lock:
            self.calls += 1
            if cached:
                self.cached_calls += 1
            else:
                self.tokens_used += tokens

    def claim_pin(self, role: str, provider: str, model: str) -> bool:
        """Pin `role` to the model that answered first; False if another model already holds the pin."""
        if role not in self.pin_roles:
            return True
        with self._lock:
            return self.pins.setdefault(role, (provider, model)) == (provider, model)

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
