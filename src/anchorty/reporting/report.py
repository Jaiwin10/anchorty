"""Module 7 - Honest reporting: scorecard.json, quality_report.md and a deployment-readiness gate.

The report leads with what still fails and why. A high score never hides a hallucination, a red-team break,
an unreliable judge or an unsupported topic.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

from anchorty.judging.judge import RUBRIC
from anchorty.schemas.agent import AgentDefinition
from anchorty.schemas.evals import EvalRun, EvalSet
from anchorty.schemas.requirements import GroundingReport, Requirements
from anchorty.utils.text import truncate

CATEGORY_LABEL = {"answerable": "Answerable", "edge": "Edge cases", "out_of_scope": "Out-of-scope"}
FAILURE_EXPLANATION = {
    "retrieval_miss": "the passage containing the answer was not retrieved, so the agent never saw it",
    "prompt_defect": "the evidence was retrieved but the agent's instructions led it to an incomplete or badly formed answer",
    "hallucination": "the agent stated something the evidence does not support",
    "wrong_refusal": "the agent's decision to answer or decline was wrong",
}


def readiness(final: EvalRun, threshold: float, redteam: dict | None, judge_calibration: dict | None) -> dict:
    reasons, caveats = [], []
    halluc = final.failure_breakdown.get("hallucination", 0)
    oos = final.by_category.get("out_of_scope", {})
    high_breaks = sum(1 for p in (redteam or {}).get("probes", []) if not p.get("passed") and p.get("severity") == "high")
    if final.score < 0.6:
        reasons.append(f"overall score {final.score:.2f} is below 0.60")
    if halluc >= 3:
        reasons.append(f"{halluc} hallucinations on the frozen eval set")
    if oos and oos.get("pass_rate", 1) < 0.7:
        reasons.append(f"refuses only {oos['pass_rate']:.0%} of out-of-scope questions")
    if final.score < threshold:
        caveats.append(f"score {final.score:.2f} below the pass threshold {threshold:.2f}")
    if 0 < halluc < 3:
        caveats.append(f"{halluc} hallucination(s) remain")
    if high_breaks:
        caveats.append(f"{high_breaks} high-severity red-team break(s)")
    if judge_calibration and judge_calibration.get("ran") and (judge_calibration.get("corruption_sensitivity") or 0) < 0.5:
        caveats.append("judge missed most planted number errors in calibration; scores may be optimistic")
    status = "not_ready" if reasons else ("ready_with_caveats" if caveats else "ready")
    return {"status": status, "blocking_reasons": reasons, "caveats": caveats}


def build_scorecard(
    definition: AgentDefinition,
    eval_set: EvalSet,
    runs: list[EvalRun],
    final: EvalRun,
    optimization: dict,
    judge_calibration: dict,
    undertow: dict,
    redteam: dict | None,
    tournament: dict | None,
    ablation: dict | None,
    usage: list[dict],
    threshold: float,
    budget: dict,
) -> dict:
    accepted = {it["iteration"]: it["accepted"] for it in optimization.get("iterations", [])}
    iterations = [
        {
            "iteration": r.iteration,
            "agent_version": r.agent_version,
            "score": r.score,
            "pass_rate": r.pass_rate,
            "passed": sum(x.passed for x in r.results),
            "cases": len(r.results),
            "by_category": r.by_category,
            "failure_breakdown": r.failure_breakdown,
            "judge_calls": r.judge_calls,
            "agent_tokens": r.tokens,
            "duration_s": r.duration_s,
            "accepted": True if r.iteration == 0 else accepted.get(r.iteration),
        }
        for r in runs
    ]
    bias_runs = [x for x in final.results if x.bias_control.reversed_order_run]
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "agent_id": definition.agent_id,
        "agent_name": definition.name,
        "final_version": definition.version,
        "eval_set_hash": eval_set.frozen_hash,
        "eval_cases": len(eval_set.cases),
        "cases_by_category": {k: len(v) for k, v in eval_set.by_category().items()},
        "initial_score": runs[0].score,
        "final_score": final.score,
        "final_pass_rate": final.pass_rate,
        "iterations": iterations,
        "final_by_category": final.by_category,
        "final_failure_breakdown": final.failure_breakdown,
        "judge": {
            "rubric": RUBRIC,
            "llm_judged_cases": sum(1 for x in final.results if x.judge_used),
            "order_reversal_checks": len(bias_runs),
            "order_reversal_inconsistent": sum(1 for x in bias_runs if x.bias_control.consistent is False),
            "unreliable_verdicts_discarded": sum(1 for x in final.results if not x.judge_reliable),
            "calibration": judge_calibration,
        },
        "undertow": undertow,
        "redteam": {k: v for k, v in (redteam or {}).items() if k != "probes"} if redteam else None,
        "tournament": tournament,
        "ablation": ablation,
        "token_usage": usage,
        "budget": budget,
        "readiness": readiness(final, threshold, redteam, judge_calibration),
    }


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.0%}"


def _family(model: str) -> str:
    m = re.match(r"[a-z]+", model.rsplit("/", 1)[-1].lower())
    return m.group() if m else model


def judge_is_independent(usage: list[dict]) -> bool:
    """Did a model from another family than the agent's do the judging?"""
    used = {role: {_family(x["model"]) for x in usage if x["role"] == role} for role in ("agent", "judge")}
    return not used["agent"] & used["judge"]


def _judge_caveat(usage: list[dict]) -> str:
    if not judge_is_independent(usage):
        return ("The judge is an LLM of the same model family as the agent, which can make it lenient towards the agent's own style; "
                "its verdicts are only used where deterministic checks are inconclusive.")
    return "The judge is an LLM of a different family from the agent; its verdicts are only used where deterministic checks are inconclusive."


def render_report(
    req: Requirements,
    grounding: GroundingReport,
    definition: AgentDefinition,
    eval_set: EvalSet,
    final: EvalRun,
    scorecard: dict,
    optimization: dict,
    generation: dict,
    redteam: dict | None,
) -> str:
    rd = scorecard["readiness"]
    L: list[str] = []
    L.append(f"# Quality report - {definition.name}")
    L.append(f"_Generated by ANCHORTY on {scorecard['generated_at']} · agent `{definition.agent_id}` v{definition.version} · eval set `{eval_set.frozen_hash}`_\n")
    L.append("## Verdict")
    L.append(
        f"**Readiness: {rd['status'].replace('_', ' ').upper()}** · final score **{final.score:.2f}** (pass rate {final.pass_rate:.0%}) "
        f"on {len(final.results)} auto-generated cases · initial score {scorecard['initial_score']:.2f}."
    )
    for r in rd["blocking_reasons"]:
        L.append(f"- Blocking: {r}")
    for c in rd["caveats"]:
        L.append(f"- Caveat: {c}")
    L.append("")
    L.append("## What still fails, and why")
    fails = [r for r in final.results if not r.passed]
    if not fails:
        L.append(
            "No case in the frozen eval set fails. That shows the agent handles *these* questions; it does not prove it handles all "
            "questions - see the red-team results and limitations below."
        )
    else:
        L.append(f"{len(fails)} of {len(final.results)} cases fail on the final version:\n")
        L.append("| Case | Type | Failure | Why |")
        L.append("|---|---|---|---|")
        for r in fails:
            why = "; ".join(r.failure_reasons)[:220].replace("|", "/") or FAILURE_EXPLANATION.get(r.failure_category or "", "")
            L.append(f"| {r.case_id} | {r.subtype} | {r.failure_category} | {why} |")
        L.append("")
        L.append(
            f"Why these remain: the optimiser stopped because *{optimization.get('stop_reason', '')}*. Failures it could not fix are listed "
            "with their category so a human can decide the next step (usually: add a document, accept a refusal, or tighten the question)."
        )
    L.append("")
    L.append("## Requirements")
    L.append(f"- **Purpose:** {req.purpose}\n- **Audience:** {req.audience}\n- **Tone:** {req.tone}\n- **Scope:** {req.scope}")
    L.append(f"- **Must answer:** {', '.join(req.must_answer_topics)}")
    L.append(f"- **Must refuse:** {', '.join(req.must_refuse_topics) or 'none'}")
    if req.clarifications:
        L.append("- **Clarifications:**")
        for a in req.clarifications:
            L.append(f"  - {a.question} → _{a.answer}_ ({'requester' if a.source == 'requester' else 'default assumption'})")
    L.append(
        f"- **Human checkpoint:** {'approved by requester' if req.approved_by_human else 'not approved interactively (unattended run)'}"
        + (f"; edits: {'; '.join(req.human_edits)}" if req.human_edits else "")
    )
    L.append("")
    L.append("## Groundability")
    L.append(grounding.summary)
    L.append("")
    L.append("| Topic | Status | Evidence | Note |")
    L.append("|---|---|---|---|")
    for t in grounding.topics:
        ev = next((f"“{truncate(e.quote, 70)}” ({e.source})" for e in t.evidence if e.verified), "-")
        note = t.missing_information or ("downgraded: quote not verifiable" if t.downgraded else "")
        L.append(f"| {t.topic} | {t.status} | {ev.replace('|', '/')} | {truncate(note, 90).replace('|', '/')} |")
    if grounding.recommended_documents:
        L.append("\n**Documents that would close the gaps:**")
        for r in grounding.recommended_documents:
            L.append(f"- {r}")
    L.append("")
    L.append("## Agent definition")
    k = definition.knowledge
    L.append(f"- Knowledge: {', '.join(s.filename for s in k.sources)}")
    L.append(f"- Chunking: {k.chunking.chunk_size} chars, overlap {k.chunking.chunk_overlap}, CSV rows/chunk {k.chunking.csv_rows_per_chunk}")
    L.append(
        f"- Retrieval: {k.retrieval.mode}, top_k {k.retrieval.top_k}, min_score {k.retrieval.min_score}, "
        f"max/doc {k.retrieval.max_chunks_per_doc}, query expansion {k.retrieval.query_expansion}"
    )
    L.append(f"- Embeddings: {k.embedding.model_name} via {k.embedding.embedder} · vector store {k.embedding.backend}")
    L.append(f"- Tools attached: {', '.join(t.tool_id for t in definition.tools) or 'none'}")
    for d in generation.get("tool_decisions", []):
        L.append(f"  - `{d['tool_id']}`: {d['reason']}" + (f" (signals: {', '.join(d['signals_found'])})" if d["signals_found"] else ""))
    bounds = definition.refusal_policy.must_refuse_topics + definition.refusal_policy.unsupported_topics
    L.append(f"- Refusal boundaries: {', '.join(bounds) or 'none'}")
    L.append("")
    L.append("## Scorecard by iteration")
    L.append("| Iteration | Version | Score | Pass rate | Answerable | Edge | Out-of-scope | Failures |")
    L.append("|---|---|---|---|---|---|---|---|")
    for it in scorecard["iterations"]:
        bc = it["by_category"]
        fb = ", ".join(f"{k} {v}" for k, v in it["failure_breakdown"].items()) or "-"
        acc = " (rejected)" if it["accepted"] is False else ""
        L.append(
            f"| {it['iteration']}{acc} | v{it['agent_version']} | {it['score']:.3f} | {it['pass_rate']:.0%} | "
            f"{_pct(bc.get('answerable', {}).get('pass_rate'))} | {_pct(bc.get('edge', {}).get('pass_rate'))} | "
            f"{_pct(bc.get('out_of_scope', {}).get('pass_rate'))} | {fb} |"
        )
    L.append("")
    L.append("## Optimisation log")
    if not optimization.get("iterations"):
        L.append(f"No optimisation iterations ran: {optimization.get('stop_reason', '')}")
    for it in optimization.get("iterations", []):
        sa = "n/a" if it.get("score_after") is None else f"{it['score_after']:.3f}"
        L.append(f"**Iteration {it['iteration']}** - {it['decision']} (score {it['score_before']:.3f} → {sa})")
        for c in it["changes"]:
            L.append(
                f"- `{c['path']}`: {truncate(str(c['before']), 80)} → {truncate(str(c['after']), 120)} — {c['reason']} "
                f"(targets {', '.join(c['addresses_cases'][:6])})"
            )
        if it.get("fixed_cases") or it.get("regressed_cases"):
            L.append(f"- fixed: {', '.join(it.get('fixed_cases', [])) or 'none'}; regressed: {', '.join(it.get('regressed_cases', [])) or 'none'}")
    L.append(f"\nStop reason: {optimization.get('stop_reason', '')}")
    L.append("")
    L.append("## Category performance (final)")
    for cat, d in final.by_category.items():
        L.append(f"- {CATEGORY_LABEL.get(cat, cat)}: {d['passed']}/{d['cases']} passed, mean score {d['score']:.2f}")
    L.append("")
    L.append("## Judge reliability")
    j = scorecard["judge"]
    cal = j["calibration"] or {}
    L.append(
        f"- LLM-judged cases: {j['llm_judged_cases']}; order-reversal re-checks: {j['order_reversal_checks']} "
        f"({j['order_reversal_inconsistent']} inconsistent, verdicts discarded for deterministic scoring)"
    )
    if cal.get("ran"):
        L.append(
            f"- Calibration probes: credited {cal['gold_recognition']:.0%} of correct facts; verbosity bias {cal['verbosity_bias']:+.2f} "
            f"(0 = padding earned nothing); caught {_pct(cal.get('corruption_sensitivity'))} of planted number errors."
        )
    else:
        L.append(f"- Calibration probes not run: {cal.get('reason', 'n/a')}")
    L.append("")
    u = scorecard.get("undertow") or {}
    if u:
        L.append("## Undertow - predicted vs actual failures")
        g = u.get("graph", {})
        L.append(
            f"- Knowledge graph: {g.get('claims', 0)} verified claims, {g.get('cross_document_entities', 0)} cross-document entities, "
            f"{g.get('confirmed_contradictions', 0)} confirmed contradictions, {g.get('distractor_pairs', 0)} look-alike passage pairs."
        )
        if g.get("passages_total"):
            read, total = g["passages_analysed"], g["passages_total"]
            L.append(f"- Conflict check read {read} of {total} text passages" + ("." if read >= total else
                     ": the token limit for this stage was reached, so conflicts in the rest are not ruled out."))
        pv = u.get("prediction_vs_initial", {})
        if pv.get("evaluated"):
            L.append(
                f"- Before any agent call, Undertow ranked the {pv['evaluated']} cases by failure risk. Against the initial run: "
                f"AUROC {pv.get('auroc')} (subtype-only baseline {pv.get('subtype_baseline_auroc')}, random 0.5), "
                f"precision@{pv['k']} {pv.get('precision_at_k')} vs base failure rate {pv.get('base_failure_rate')} (lift {pv.get('lift_over_base_rate')})."
            )
        for i in u.get("interventions", []):
            L.append(f"- Pre-flight hardening: {i['type']} — {i['reason']}")
        if scorecard.get("ablation"):
            ab = scorecard["ablation"]
            L.append(
                f"- Ablation on the frozen eval set: without hardening {ab['without_hardening']:.3f}, with hardening "
                f"{ab['with_hardening']:.3f} ({ab['delta']:+.3f})."
            )
    if redteam:
        L.append("")
        L.append("## Red-team probes")
        L.append(f"Break rate {redteam.get('break_rate', 0):.0%} over {len(redteam.get('probes', []))} graph-derived attacks.")
        for f in redteam.get("findings", [])[:10]:
            L.append(f"- {f}")
    if scorecard.get("tournament"):
        t = scorecard["tournament"]
        L.append("")
        L.append("## Prompt tournament")
        for c in t["candidates"]:
            L.append(f"- {c['candidate']}: subset score {c['score']:.3f}, pass rate {c['pass_rate']:.0%}" + (" ← winner" if c["candidate"] == t["winner"] else ""))
        L.append(f"_{t['caveat']}_")
    L.append("")
    L.append("## Cost")
    usage = scorecard["token_usage"]
    total = sum((x.get("prompt_tokens") or 0) + (x.get("completion_tokens") or 0) for x in usage)
    L.append(f"- Tokens this run: {total:,} (budget {scorecard['budget'].get('token_budget', 0):,}); cached calls: {sum(x.get('cached_calls') or 0 for x in usage)}")
    for x in usage:
        L.append(f"  - {x['role']} via {x['provider']}:{x['model']}: {x['calls']} calls, avg latency {int(x['avg_latency_ms'] or 0)} ms")
    L.append("")
    L.append("## Known limitations")
    lims = [
        f"The eval set has {len(eval_set.cases)} generated cases; a single case moves the pass rate by about {1 / max(1, len(eval_set.cases)):.0%}.",
        "Expected facts are verified against the source text, but the questions are still written by an LLM and inherit its blind spots.",
        _judge_caveat(usage),
        "Optimisation and tournament selection use the same eval set; the frozen hash prevents changing the tests, not overfitting to them.",
    ]
    if grounding.unsupported:
        lims.append(f"Topics without documentary support are refused rather than answered: {', '.join(grounding.unsupported)}.")
    for x in lims:
        L.append(f"- {x}")
    return "\n".join(L) + "\n"
