"""Pipelines for finished agents: regression mode (documents changed) and factory-vs-human baseline comparison."""

from __future__ import annotations

import shutil
from datetime import UTC, datetime
from pathlib import Path

from anchorty.document_processing.loaders import load_folder
from anchorty.generator.agent_generator import AgentGenerator
from anchorty.judging.judge import Judge
from anchorty.llm import run_scope
from anchorty.pipeline.factory import Factory, FactoryError, Workspace
from anchorty.schemas.agent import AgentDefinition
from anchorty.schemas.evals import EvalRun, EvalSet
from anchorty.schemas.requirements import Requirements
from anchorty.utils.jsonx import read_json, write_json
from anchorty.utils.text import quote_in_text


def _final_run(ws: Workspace, version: int) -> EvalRun | None:
    best = None
    for p in sorted((ws.artifacts_dir / "eval_results").glob("iteration_*.json")):
        run = EvalRun.model_validate(read_json(p))
        if run.agent_version == version:
            best = run
    return best


def run_regression(factory: Factory, agent_id: str, new_docs_dir: Path) -> dict:
    """Documents changed: regenerate the agent from the same requirements on the new documents, re-run the OLD
    frozen eval set, and report what broke - separating agent regressions from tests made stale by the change."""
    ws = factory.workspace(agent_id)
    req = Requirements.model_validate(read_json(ws.artifact("requirements.json")))
    old_eval = EvalSet.model_validate(read_json(ws.artifact("eval_set.json")))
    old_def = AgentDefinition.model_validate(read_json(ws.artifact("agent_definition.json")))
    old_run = _final_run(ws, old_def.version)
    if old_run is None:
        raise FactoryError("No evaluation results for the current agent version; run the factory first.")

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    rws = Workspace(agent_id, ws.root / "regression" / stamp)
    for d in ("documents", "artifacts", "index"):
        (rws.root / d).mkdir(parents=True, exist_ok=True)
    for p in sorted(Path(new_docs_dir).iterdir()):
        if p.is_file() and not p.name.startswith("."):
            shutil.copy2(p, rws.documents_dir / p.name)
    docs = load_folder(rws.documents_dir)
    new_text = "\n".join(d.text for d in docs if d.ok)

    run_id = factory.store.start_run("regression", agent_id)
    ctx = factory._ctx(run_id)
    with run_scope(ctx):
        grounding = factory.assess_grounding(rws, docs, req, run_id)
        idx = factory.analysis_index(rws, docs)
        new_def, _gen_report = AgentGenerator(factory.client, factory.settings).generate(agent_id, req, grounding, docs, idx.stats())
        new_def.version = old_def.version + 1
        new_def.owner_rulings = list(old_def.owner_rulings)
        new_def.meta.parent_version = old_def.version
        new_def.meta.change_summary = f"regenerated after document change ({stamp})"
        runtime = factory.build_runtime(rws, docs, new_def)
        new_run = factory.eval_runner(Judge(factory.client)).run(runtime, old_eval, iteration=0, on_progress=factory._progress_cb(run_id, rws, ctx))

    old_by = {r.case_id: r for r in old_run.results}
    rows = []
    for case in old_eval.cases:
        o, n = old_by.get(case.case_id), next(r for r in new_run.results if r.case_id == case.case_id)
        stale = bool(case.supporting_quotes) and not any(q and quote_in_text(q, new_text, threshold=0.85) for q in case.supporting_quotes)
        was, now = bool(o and o.passed), n.passed
        if was and not now:
            verdict = "stale_test" if stale else "regression"
        elif not was and now:
            verdict = "fixed"
        else:
            verdict = "still_pass" if now else ("still_fail_stale" if stale else "still_fail")
        rows.append({"case_id": case.case_id, "subtype": case.subtype, "question": case.question, "before": was, "after": now, "stale": stale,
                     "verdict": verdict, "failure_after": n.failure_category, "reasons_after": n.failure_reasons})
    summary = {
        "agent_id": agent_id,
        "timestamp": stamp,
        "old_version": old_def.version,
        "new_version": new_def.version,
        "eval_set_hash": old_eval.frozen_hash,
        "score_before": old_run.score,
        "score_after": new_run.score,
        "regressions": [r["case_id"] for r in rows if r["verdict"] == "regression"],
        "stale_tests": [r["case_id"] for r in rows if r["stale"]],
        "fixed": [r["case_id"] for r in rows if r["verdict"] == "fixed"],
        "documents_before": [s.filename for s in old_def.knowledge.sources],
        "documents_after": [d.filename for d in docs if d.ok],
        "grounding_after": {"supported": grounding.supported, "unsupported": grounding.unsupported},
        "cases": rows,
    }
    write_json(rws.artifact("agent_definition.json"), new_def)
    write_json(rws.artifact("eval_results.json"), new_run)
    write_json(rws.artifact("regression_report.json"), summary)
    write_json(ws.artifact("regression", f"regression_{stamp}.json"), summary)
    factory.store.add_kb_version(agent_id, len(factory.store.list_kb_versions(agent_id)) + 1,
                                 {"documents": [{"filename": d.filename, "sha256": d.sha256, "chars": d.char_count} for d in docs if d.ok], "regression_run": stamp})
    factory.store.finish_run(run_id, "succeeded", {"score_before": old_run.score, "score_after": new_run.score, "regressions": len(summary["regressions"])})
    return summary


def run_baseline(factory: Factory, agent_id: str, baseline_definition: Path) -> dict:
    """Evaluate a hand-written definition on the factory agent's frozen eval set and compare case by case."""
    ws = factory.workspace(agent_id)
    eval_set = EvalSet.model_validate(read_json(ws.artifact("eval_set.json")))
    factory_def = AgentDefinition.model_validate(read_json(ws.artifact("agent_definition.json")))
    factory_run = _final_run(ws, factory_def.version)
    if factory_run is None:
        raise FactoryError("No evaluation results for the factory agent")
    human = AgentDefinition.model_validate(read_json(baseline_definition))
    if human.meta.authored_by != "human":
        raise FactoryError("Baseline definition must declare meta.authored_by = 'human'")
    docs = factory.documents(ws)
    run_id = factory.store.start_run("baseline", agent_id)
    ctx = factory._ctx(run_id)
    with run_scope(ctx):
        runtime = factory.build_runtime(ws, docs, human)
        human_run = factory.eval_runner(Judge(factory.client)).run(runtime, eval_set, iteration=0, on_progress=factory._progress_cb(run_id, ws, ctx))
    f_by = {r.case_id: r for r in factory_run.results}
    factory_wins, human_wins = [], []
    for h in human_run.results:
        f = f_by[h.case_id]
        if f.passed and not h.passed:
            factory_wins.append({"case_id": h.case_id, "subtype": h.subtype, "human_failure": h.failure_category, "why": h.failure_reasons[:2]})
        elif h.passed and not f.passed:
            human_wins.append({"case_id": h.case_id, "subtype": h.subtype, "factory_failure": f.failure_category, "why": f.failure_reasons[:2]})
    cats = sorted(set(human_run.by_category) | set(factory_run.by_category))
    report = {
        "agent_id": agent_id,
        "eval_set_hash": eval_set.frozen_hash,
        "factory": {"version": factory_def.version, "score": factory_run.score, "pass_rate": factory_run.pass_rate, "failures": factory_run.failure_breakdown},
        "human": {"score": human_run.score, "pass_rate": human_run.pass_rate, "failures": human_run.failure_breakdown,
                  "tokens": human_run.tokens, "tools": [t.tool_id for t in human.tools]},
        "by_category": {c: {"factory": factory_run.by_category.get(c), "human": human_run.by_category.get(c)} for c in cats},
        "factory_wins": factory_wins,
        "human_wins": human_wins,
        "caveat": "The factory agent was optimised against this eval set; the human baseline was not. Treat the comparison as indicative.",
    }
    write_json(ws.artifact("baseline", "human_eval_results.json"), human_run)
    write_json(ws.artifact("baseline", "baseline_comparison.json"), report)
    factory.store.finish_run(run_id, "succeeded", {"human_score": human_run.score, "factory_score": factory_run.score})
    return report
