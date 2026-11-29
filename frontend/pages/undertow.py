from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st
from frontend import ui
from frontend.services import agent_picker, factory, job_manager

from anchorty.llm import RunContext, run_scope
from anchorty.schemas.evals import EvalRun
from anchorty.schemas.requirements import GroundingReport
from anchorty.undertow.graph import KnowledgeGraph
from anchorty.utils.jsonx import write_json

ui.header(
    "Undertow",
    "Predictive failure intelligence. Undertow maps the knowledge base into a claim graph, finds contradictions and look-alike passages, "
    "predicts which tests will fail before the agent answers any of them, attacks the agent where the graph says it is weak - and then "
    "scores its own predictions against what really happened.",
    "Quality · Signature technology",
)
agent = agent_picker()
if agent is None:
    ui.empty("No Undertow analyses yet", "Undertow runs as part of every factory build.")
    st.stop()
root = Path(agent["root_dir"])
art = root / "artifacts"
kg_raw = ui.load_json(art / "undertow" / "knowledge_graph.json")
if not kg_raw:
    ui.empty("No knowledge graph for this agent", "It was built before Undertow, or the run stopped before the graph stage.")
    st.stop()
kg = KnowledgeGraph.model_validate(kg_raw)
preds = ui.load_json(art / "undertow" / "predictions.json") or {}
scoring = ui.load_json(art / "undertow" / "prediction_scoring.json") or {}
redteam = ui.load_json(art / "undertow" / "redteam.json")
ablation = ui.load_json(art / "undertow" / "ablation.json")
pv = scoring.get("prediction_vs_initial", {})

c = st.columns(5)
with c[0]:
    ui.tile("Verified claims", str(kg.stats.get("claims", 0)), f"{kg.extraction_report.get('dropped_unverified', 0)} unverifiable dropped")
with c[1]:
    ui.tile("Cross-doc entities", str(kg.stats.get("cross_document_entities", 0)))
with c[2]:
    ui.tile("Contradictions", str(kg.stats.get("confirmed_contradictions", 0)), f"of {kg.stats.get('conflict_candidates', 0)} candidates")
with c[3]:
    ui.tile("Look-alike pairs", str(kg.stats.get("distractor_pairs", 0)), "near-duplicate passages, different numbers")
with c[4]:
    ui.tile("Prediction AUROC", ui.score(pv.get("auroc")), f"baseline {ui.score(pv.get('subtype_baseline_auroc'))} · random 0.50")

tabs = st.tabs(["Knowledge graph", "Predicted vs actual", "Red-team lab", "Hardening & ablation"])
with tabs[0]:
    st.graphviz_chart(kg.to_dot(), use_container_width=True)
    st.caption("Boxes are documents, ovals are entities described in more than one document. Red edges: confirmed contradictions. Dashed: look-alike passages.")
    if kg.conflicts:
        st.markdown("**Contradiction candidates (deterministic) and verdicts (LLM adjudicator)**")
        for cf in kg.conflicts:
            tone = {"contradiction": "bad", "superseded": "bad", "different_context": "neutral", "same_value": "neutral"}.get(cf.verdict, "warn")
            st.markdown(f"{ui.chip_html(cf.verdict.replace('_', ' '), tone)} **{cf.subject}** · {cf.attribute} — <span class='anc-muted'>{cf.explanation}</span>", unsafe_allow_html=True)
            for cl in cf.claims:
                ui.quote(cl.quote, f"{cl.source} · {cl.chunk_id}")
    if kg.distractors:
        st.markdown("**Look-alike passages**")
        st.dataframe(pd.DataFrame([d.model_dump() for d in kg.distractors]), hide_index=True, use_container_width=True)
    with st.expander(f"All {len(kg.claims)} claims"):
        st.dataframe(pd.DataFrame([cl.model_dump() for cl in kg.claims]), hide_index=True, use_container_width=True, height=360)

with tabs[1]:
    if not preds:
        ui.empty("No sealed predictions", "Predictions are written before the initial evaluation.")
    else:
        st.markdown(f"Predictions sealed before any agent call · hash `{preds.get('hash')}` · weights: **{preds.get('weights_source')}**")
        if pv.get("evaluated"):
            m = st.columns(5)
            with m[0]:
                ui.tile("Precision@k", ui.score(pv.get("precision_at_k")), f"k = {pv.get('k')} actual failures")
            with m[1]:
                ui.tile("Lift", f"{pv.get('lift_over_base_rate') or '—'}×", f"base failure rate {ui.pct(pv.get('base_failure_rate'))}")
            with m[2]:
                ui.tile("Recall @ risk≥0.5", ui.pct(pv.get("recall_at_0_5")))
            with m[3]:
                ui.tile("Category accuracy", ui.pct(pv.get("category_accuracy_on_caught_failures")), "on caught failures")
            with m[4]:
                ui.tile("Brier score", ui.score(pv.get("brier"), 3), "lower is better")
        runs = {}
        for p in sorted((art / "eval_results").glob("iteration_*.json")):
            r = EvalRun.model_validate(ui.load_json(p))
            runs[r.iteration] = r
        if 0 in runs:
            actual = {r.case_id: r for r in runs[0].results}
            rows = []
            for p in sorted(preds["predictions"], key=lambda x: -x["risk"]):
                a = actual.get(p["case_id"])
                rows.append({"Case": p["case_id"], "Predicted risk": p["risk"], "Predicted failure": p["predicted_category"],
                             "Drivers": ", ".join(p["drivers"]), "Actually failed": (not a.passed) if a else None,
                             "Actual failure": (a.failure_category or "") if a else "", "Question": a.question if a else ""})
            st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True, height=460,
                         column_config={"Predicted risk": st.column_config.ProgressColumn("Predicted risk", min_value=0, max_value=1, format="%.2f")})
            st.caption("Sorted by predicted risk. A useful predictor puts the actual failures near the top. "
                       "The subtype baseline is in-sample (it sees the outcomes), so it is an optimistic yardstick.")

with tabs[2]:
    if redteam:
        st.markdown(f"**Break rate {ui.pct(redteam['break_rate'])}** over {len(redteam['probes'])} attacks derived from the graph · probe-risk AUROC {ui.score(redteam.get('risk_auroc'))}")
        st.dataframe(pd.DataFrame([{"Kind": p["probe"]["kind"], "Probe": p["probe"]["question"], "Held": p["passed"], "Finding": p["finding"], "Severity": p["severity"],
                                    "Answer": p["answer"][:200]} for p in redteam["probes"]]), hide_index=True, use_container_width=True)
    else:
        ui.empty("No red-team results", "Red-teaming was disabled for this run or has not run yet.")
    jobs = job_manager()
    grounding_raw = ui.load_json(art / "grounding_report.json")
    if grounding_raw and (art / "agent_definition.json").exists():
        rk = f"rt_job_{agent['id']}"
        job = jobs.get(st.session_state.get(rk, ""))
        if job and job.alive:
            st.info("Red-team probes are running…")
            if st.button("Refresh"):
                st.rerun()
        elif job and job.error:
            st.error(job.error)
        if st.button("Run red-team probes now", help="Uses the configured LLM provider: phrases probes, then queries the agent."):
            f = factory()
            run_id = f.store.start_run("redteam", agent["id"])

            def task(agent=agent, run_id=run_id):  # noqa: ANN001, ANN202
                from anchorty.runtime import AgentRuntime
                from anchorty.undertow.redteam import run_redteam

                with run_scope(RunContext(run_id=run_id, token_budget=f.settings.run_token_budget)):
                    rt = AgentRuntime.from_bundle(root, f.client)
                    rep = run_redteam(rt, kg, GroundingReport.model_validate(grounding_raw), f.client)
                write_json(art / "undertow" / "redteam.json", rep)
                f.store.finish_run(run_id, "succeeded", {"break_rate": rep.break_rate})
                f.store.add_event(run_id, "redteam", f"Manual red-team: {len(rep.probes)} probes, break rate {rep.break_rate:.0%}", agent_id=agent["id"])

            st.session_state[rk] = jobs.start_task("redteam", run_id, agent["id"], task).run_id
            st.rerun()

with tabs[3]:
    interventions = scoring.get("interventions", [])
    if interventions:
        for i in interventions:
            st.markdown(f"- **{i['type'].replace('_', ' ')}** — {i['reason']}")
    else:
        st.caption("No pre-flight interventions were needed for this knowledge base.")
    if ablation:
        a1, a2, a3 = st.columns(3)
        with a1:
            ui.tile("Without hardening", ui.score(ablation["without_hardening"], 3), f"pass rate {ui.pct(ablation['without_pass_rate'])}")
        with a2:
            ui.tile("With hardening", ui.score(ablation["with_hardening"], 3), f"pass rate {ui.pct(ablation['with_pass_rate'])}")
        with a3:
            ui.tile("Effect", f"{ablation['delta']:+.3f}", "same frozen eval set")
    else:
        st.caption("Ablation was not run for this agent (enable it at the requirements checkpoint; it costs one extra evaluation pass).")
