"""Runs a frozen eval set against an agent runtime and aggregates a scorecard row."""

from __future__ import annotations

import time
from collections.abc import Callable

from valverde.judging.judge import Judge
from valverde.llm import BudgetExceededError, LLMError
from valverde.runtime.agent_runtime import AgentRuntime
from valverde.schemas.evals import CaseResult, EvalRun, EvalSet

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


class EvalRunner:
    def __init__(self, judge: Judge):
        self.judge = judge

    def run(
        self,
        runtime: AgentRuntime,
        eval_set: EvalSet,
        iteration: int,
        case_ids: list[str] | None = None,
        on_progress: ProgressFn | None = None,
    ) -> EvalRun:
        t0 = time.perf_counter()
        judge_calls_before = self.judge.llm_calls
        cases = [c for c in eval_set.cases if case_ids is None or c.case_id in case_ids]
        results: list[CaseResult] = []
        for i, case in enumerate(cases, start=1):
            turn, err = None, None
            try:
                turn = runtime.answer(case.question)
            except BudgetExceededError:
                raise
            except (LLMError, ValueError) as exc:
                err = f"{type(exc).__name__}: {exc}"
            try:
                result = self.judge.score(case, turn, err)
            except BudgetExceededError:
                raise
            except LLMError as exc:
                result = self.judge.score(case, turn, f"judge failure: {exc}")
            results.append(result)
            if on_progress:
                on_progress(i, len(cases), result)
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
