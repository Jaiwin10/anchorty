"""Prompt tournament (bonus): the generator proposes alternative prompt strategies; a stratified subset of the
frozen eval set picks the winner. Only prompt sections differ between candidates, so the comparison isolates
the prompt. Selection on a subset of the same eval set can overfit; the report says so and the full eval set
re-scores the winner afterwards."""

from __future__ import annotations

from collections.abc import Callable

from pydantic import BaseModel, Field

from anchorty.evaluation.runner import EvalRunner
from anchorty.llm import ChatMessage, LLMClient, StructuredOutputError
from anchorty.optimization.optimizer import _set_section
from anchorty.runtime.agent_runtime import AgentRuntime
from anchorty.schemas.agent import AgentDefinition
from anchorty.schemas.evals import EvalSet
from anchorty.utils.prompts import render_prompt

STRATEGIES = {
    "evidence_first": "Terse and evidence-first: open with the exact answer quoted from the evidence, then the citation; "
    "minimal prose; very explicit refusal triggers.",
    "guided_explainer": "Helpful explainer: answer directly, then list conditions, exceptions and next steps from the evidence; "
    "explicitly name ambiguity and ask a clarifying question when the user's situation matters.",
}
EDITABLE = ("identity", "scope", "grounding", "citations", "refusals", "conflicts", "tools")


class _Variant(BaseModel):
    sections: dict[str, str] = Field(default_factory=dict)
    strategy_summary: str = ""


def stratified_subset(eval_set: EvalSet, size: int = 10) -> list[str]:
    quotas = {"answerable": max(1, size // 2), "edge": max(1, size * 3 // 10), "out_of_scope": max(1, size // 5)}
    out = []
    for cat, q in quotas.items():
        out += [c.case_id for c in eval_set.cases if c.category == cat][:q]
    return out


def make_variants(base: AgentDefinition, client: LLMClient) -> tuple[list[tuple[str, AgentDefinition, str]], list[str]]:
    variants: list[tuple[str, AgentDefinition, str]] = [("generated_baseline", base, "the generator's original prompt")]
    errors = []
    sections = "\n\n".join(f"[{s.id}] {s.text}" for s in base.ordered_sections() if s.id in EDITABLE)
    for name, strategy in STRATEGIES.items():
        try:
            v, _ = client.structured(
                [ChatMessage(role="user", content=render_prompt("tournament_prompt", strategy=strategy, sections=sections))], _Variant, "generator", max_tokens=3000
            )
        except StructuredOutputError as exc:
            errors.append(f"{name}: {exc}")
            continue
        d = base.model_copy(deep=True)
        for sid, text in v.sections.items():
            if sid in EDITABLE and text.strip():
                _set_section(d, sid, text.strip())
        # hard rules survive any rewrite: re-append the refusal boundary list and grounding rule from the base
        for sid in ("grounding", "refusals"):
            base_text = base.section(sid).text  # type: ignore[union-attr]
            cur = d.section(sid)
            if cur and base_text.splitlines()[-1] not in cur.text:
                _set_section(d, sid, cur.text + "\n" + base_text.splitlines()[-1])
        d.meta.change_summary = f"tournament candidate: {name}"
        try:
            variants.append((name, AgentDefinition.model_validate(d.model_dump()), v.strategy_summary or strategy))
        except ValueError as exc:
            errors.append(f"{name}: invalid definition: {exc}")
    return variants, errors


def run_tournament(
    base: AgentDefinition,
    client: LLMClient,
    build_runtime: Callable[[AgentDefinition], AgentRuntime],
    runner: EvalRunner,
    eval_set: EvalSet,
    subset_size: int = 10,
) -> tuple[AgentDefinition, dict]:
    variants, errors = make_variants(base, client)
    subset = stratified_subset(eval_set, subset_size)
    table = []
    best: tuple[float, float, str, AgentDefinition] | None = None
    for name, d, summary in variants:
        run = runner.run(build_runtime(d), eval_set, iteration=-1, case_ids=subset)
        row = {"candidate": name, "strategy": summary, "score": run.score, "pass_rate": run.pass_rate, "by_category": run.by_category,
               "failures": run.failure_breakdown, "tokens": run.tokens}
        table.append(row)
        # a challenger must beat the incumbent's score outright; ties keep the earlier (simpler) candidate
        if best is None or run.score > best[0] + 1e-9:
            best = (run.score, -run.tokens, name, d)
    assert best is not None
    winner = best[3]
    report = {
        "subset_case_ids": subset,
        "candidates": table,
        "winner": best[2],
        "errors": errors,
        "caveat": "Selected on a stratified subset of the frozen eval set; the winner is re-scored on the full set. "
        "Small subsets make close results noisy.",
    }
    return winner, report
