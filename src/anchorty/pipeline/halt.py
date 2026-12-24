"""Controlled stops: what the factory does when it runs out of tokens or of model providers.

A build can lose its models mid-run: the per-run token budget is spent, a provider's daily quota is gone and the
local fallback is down, or every provider is unreachable. None of these are bugs in the agent being built, so the
factory never surfaces them as a traceback. Instead:

* after the first evaluation pass exists, later stages (tournament, ablation, optimisation, red-team) are skipped
  and the run finishes with the best agent so far and an honest report of what did not run;
* before that point there is nothing worth scoring, so the run stops, keeps every artifact it already produced,
  and writes ``run_halt.json`` plus a short ``quality_report.md`` explaining why and when a retry can succeed.

Completed LLM calls are cached, so a retry replays the finished stages without spending tokens again.
"""

from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass

from anchorty.llm import BudgetExceededError, LLMRequestError, LLMUnavailableError, RunCancelledError

HALT_ERRORS: tuple[type[Exception], ...] = (BudgetExceededError, LLMUnavailableError, LLMRequestError)

_ORG = re.compile(r"org_[A-Za-z0-9]+")
_TRY_AGAIN = re.compile(r"try again in ((?:\d+h)?(?:\d+m)?(?:[\d.]+s)?)", re.I)
_DAILY = re.compile(r"per day|\(TPD\)|\(RPD\)", re.I)


@dataclass
class Halt:
    kind: str  # cancelled | budget | daily_quota | providers_unavailable
    stage: str
    summary: str
    retry_hint: str
    retry_after: str | None
    detail: str
    at_unix: float

    @property
    def status(self) -> str:
        if self.kind == "cancelled":
            return "stopped_user"
        return "stopped_budget" if self.kind == "budget" else "stopped_quota"

    def to_dict(self) -> dict:
        return {**asdict(self), "status": self.status}


def describe(exc: BaseException, stage: str) -> Halt:
    """Classify a halting error into something a person can act on. Org ids are redacted from provider text."""
    detail = _ORG.sub("org_…", str(exc))[:1500]
    wait = _TRY_AGAIN.search(detail)
    retry_after = wait.group(1) if wait else None
    if isinstance(exc, RunCancelledError):
        return Halt("cancelled", stage, "You stopped this build.", "Resume it whenever you like.", None, detail, time.time())
    if isinstance(exc, BudgetExceededError):
        return Halt("budget", stage, "The run's token budget was spent.",
                    "Raise ANCHORTY_RUN_TOKEN_BUDGET or disable the tournament/red-team stages, then rerun.",
                    None, detail, time.time())
    if _DAILY.search(detail):
        return Halt("daily_quota", stage, "The primary provider's daily token quota is exhausted and no fallback answered.",
                    "Rerun after the quota window rolls over" + (f" (provider said ~{retry_after})" if retry_after else "")
                    + ", start Ollama so the fallback can take over, or route roles to models with separate quotas.",
                    retry_after, detail, time.time())
    return Halt("providers_unavailable", stage, "Every configured model provider failed for this call.",
                "Check `anchorty health`, then rerun; finished stages are replayed from the cache.",
                retry_after, detail, time.time())


def render_halt_report(agent_name: str, halt: Halt, finished: list[str]) -> str:
    done = ", ".join(finished) if finished else "none"
    return (
        f"# Quality report - {agent_name}\n\n"
        f"## Verdict\n**Not built.** The run stopped during *{halt.stage}* before the agent could be tested, "
        f"so there is no score to report. Nothing below is an estimate.\n\n"
        f"## Why it stopped\n{halt.summary}\n\n> {halt.detail[:400]}\n\n"
        f"## What to do\n{halt.retry_hint}\n\n"
        f"## What finished\nStages completed and kept: {done}. Their LLM calls are cached, so a rerun does not pay for them twice.\n"
    )
