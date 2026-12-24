"""Runs a frozen eval set against an agent runtime and aggregates a scorecard row."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Protocol

from anchorty.judging.judge import Judge
from anchorty.llm import BudgetExceededError, LLMError, LLMUnavailableError
from anchorty.runtime.agent_runtime import AgentRuntime
from anchorty.schemas.agent import definition_hash
from anchorty.schemas.evals import CaseResult, EvalCase, EvalRun, EvalSet
from anchorty.utils.parallel import parallel_map

ProgressFn = Callable[[int, int, CaseResult], None]


def aggregate(results: list[CaseResult]) -> tuple[float, float, dict, dict]:
    n = len(results) or 1
    score = sum(r.score for r in results) / n
    pass_rate = sum(r.passed for r in results) / n
    by_cat: dict[str, dict] = {}
    for r in results:
        d = by_cat.setdefault(r.category, {"cases": 0, "passed": 0, "score_sum": 0.0})
        d["cases"] += 1
        d["passed"] += int(r.passed)
        d["score_sum"] += r.score
    for d in by_cat.values():
        d["score"] = round(d.pop("score_sum") / d["cases"], 3)
        d["pass_rate"] = round(d["passed"] / d["cases"], 3)
    breakdown: dict[str, int] = {}
    for r in results:
        if not r.passed and r.failure_category:
            breakdown[r.failure_category] = breakdown.get(r.failure_category, 0) + 1
    return round(score, 4), round(pass_rate, 4), by_cat, breakdown


class Ledger(Protocol):
    def get(self, def_hash: str, case: EvalCase) -> CaseResult | None: ...

    def put(self, def_hash: str, case: EvalCase, result: CaseResult) -> None: ...


class EvalRunner:
    """Asks the questions `workers` at a time. With a ledger, answers survive an interrupted pass."""

    def __init__(self, judge: Judge, workers: int = 1, ledger: Ledger | None = None, on_progress: ProgressFn | None = None):
        self.judge = judge
        self.workers = workers
        self.ledger = ledger
        self.on_progress = on_progress  # used for every pass that is not given its own

    def _grade(self, runtime: AgentRuntime, case: EvalCase) -> CaseResult:
        """Losing the models or the budget says nothing about the agent, so it stops the pass instead of failing a case."""
        try:
            turn, err = runtime.answer(case.question), None
        except (LLMUnavailableError, BudgetExceededError):
            raise
        except (LLMError, ValueError) as exc:
            turn, err = None, f"{type(exc).__name__}: {exc}"
        try:
            return self.judge.score(case, turn, err)
        except (LLMUnavailableError, BudgetExceededError):
            raise
        except LLMError as exc:
            return self.judge.score(case, turn, f"judge failure: {exc}")

    def run(
        self,
        runtime: AgentRuntime,
        eval_set: EvalSet,
        iteration: int,
        case_ids: list[str] | None = None,
        on_progress: ProgressFn | None = None,
    ) -> EvalRun:
        on_progress = on_progress or self.on_progress
        t0 = time.perf_counter()
        judge_calls_before = self.judge.llm_calls
        cases = [c for c in eval_set.cases if case_ids is None or c.case_id in case_ids]
        def_hash = definition_hash(runtime.definition)
        lock, done = threading.Lock(), 0

        def one(case: EvalCase) -> CaseResult:
            nonlocal done
            result = self.ledger.get(def_hash, case) if self.ledger else None
            if result is None:
                result = self._grade(runtime, case)
                if self.ledger:
                    self.ledger.put(def_hash, case, result)
            with lock:
                done += 1
                if on_progress:
                    on_progress(done, len(cases), result)
            return result

        results = parallel_map(one, cases, self.workers)
        score, pass_rate, by_cat, breakdown = aggregate(results)
        return EvalRun(
            agent_id=runtime.definition.agent_id,
            agent_version=runtime.definition.version,
            iteration=iteration,
            eval_set_hash=eval_set.frozen_hash,
            results=results,
            score=score,
            pass_rate=pass_rate,
            by_category=by_cat,
            failure_breakdown=breakdown,
            judge_calls=self.judge.llm_calls - judge_calls_before,
            tokens=sum(r.tokens for r in results),
            duration_s=round(time.perf_counter() - t0, 1),
        )
