from __future__ import annotations

import html
import itertools

import pandas as pd
import streamlit as st
from frontend import charts, ui
from frontend.data import Artifacts
from frontend.services import agent_picker, factory, health, job_manager

from anchorty.llm import RunContext, run_scope
from anchorty.schemas.requirements import GroundingReport
from anchorty.undertow.graph import KnowledgeGraph
from anchorty.utils.jsonx import write_json

ui.page_header(
    "Undertow",
    "Undertow looks for the currents that pull an agent under before anyone asks it a question: documents that contradict each other, "
    "near-identical passages with different numbers, and topics the documents never cover. It predicts which tests will fail, seals "
    "those predictions, attacks the finished agent where the map says it is weak, then scores its own predictions.",
    "Quality / Undertow",
)
agent = agent_picker()
if agent is None:
    ui.empty("No Undertow analyses yet", "Undertow runs as part of every factory build.")
    st.stop()
A = Artifacts(agent)
ui.agent_banner(agent, A.scorecard)
kg = A.graph
if kg is None:
    ui.empty("No knowledge map for this agent", "Its build stopped before the Undertow stage; the Reports page explains why.")
    st.stop()

preds, scoring, redteam = A.predictions, A.prediction_scoring, A.redteam
pv = scoring.get("prediction_vs_initial", {})
conf = kg.confirmed_conflicts()

ui.flow([
    ("1 · map", "Claim graph", f"{kg.stats.get('claims', 0)} verified claims across {len(kg.stats.get('sources', []))} documents, linked by entity."),
    ("2 · find", "Conflicts and look-alikes", f"{len(conf)} confirmed conflict(s) of {kg.stats.get('conflict_candidates', 0)} candidates · "
     f"{kg.stats.get('distractor_pairs', 0)} look-alike passage pair(s)."),
    ("3 · predict", "Sealed predictions", f"{len(preds.get('predictions', []))} test cases risk-scored and hashed before the agent answered any."),
    ("4 · attack", "Red-team", (f"{len(redteam['probes'])} graph-derived attacks, {redteam['break_rate']:.0%} broke the agent." if redteam
                                 else "Not run for this agent.")),
])

tabs = st.tabs(["Conflicts", "Knowledge map", "Predicted vs actual", "Red-team", "Hardening"])

# --------------------------------------------------------------------------------------------- conflicts
with tabs[0]:
    if not kg.conflicts:
        ui.empty("No conflicting values found", "No two passages state different numbers for the same subject and attribute.")
    hardened = next((s["text"] for s in (A.definition or {}).get("prompt_sections", []) if s["id"] == "conflicts"), "")
    for cf in kg.conflicts:
        confirmed = cf.verdict in ("contradiction", "superseded")
        ui.section(f"{cf.subject} · {cf.attribute}", "confirmed: disclosed to the agent" if confirmed else "not treated as a conflict")
        tone = "bad" if confirmed else "neutral"
        extra = f" {ui.badge_html('reclassified by verification', 'warn')}" if cf.downgraded else ""
        st.markdown(f"{ui.badge_html(cf.verdict.replace('_', ' '), tone)}{extra}", unsafe_allow_html=True)
        cols = st.columns(len(cf.claims[:3]), gap="medium")
        for col, cl in zip(cols, cf.claims[:3], strict=False):
            with col:
                current = " · marked current" if cf.newer_claim_id and cl.claim_id == cf.newer_claim_id else ""
                st.markdown(f"<div class='a-panel'><div class='a-muted a-mono'>{html.escape(cl.source)}{current}</div>"
                            f"<div style='font-size:1.15rem;font-weight:650;margin:.2rem 0'>{html.escape(cl.value)}</div>"
                            f"<div class='a-quote'>{html.escape(cl.quote)}</div></div>", unsafe_allow_html=True)
        if cf.explanation:
            st.markdown(f"<span class='a-muted'>Adjudicator: {html.escape(cf.explanation)}</span>", unsafe_allow_html=True)
        if cf.scope_quotes:
            st.markdown("<span class='a-muted'>Scope evidence: " + html.escape(" | ".join(f"{k}: “{v}”" for k, v in cf.scope_quotes.items()))
                        + "</span>", unsafe_allow_html=True)
    if conf and hardened:
        with st.expander("What the agent was told before testing"):
            st.code(hardened, language="text", wrap_lines=True)
    st.markdown("<span class='a-muted'>Verdicts: <b>contradiction</b> the documents disagree · <b>superseded</b> the same rule at different "
                "dates or versions · <b>different context</b> genuinely different situations, proven with verbatim scope quotes from both "
                "documents, otherwise downgraded.</span>", unsafe_allow_html=True)


# --------------------------------------------------------------------------------------------- knowledge map
def to_dot(g: KnowledgeGraph, max_entities: int = 18) -> str:
    def esc(s: str) -> str:
        return s.replace('"', "'")

    sources = sorted({c.source for c in g.claims})
    ents = sorted(((k, v) for k, v in g.entities.items() if len(v["sources"]) >= 2), key=lambda kv: -len(kv[1]["claim_ids"]))[:max_entities]
    out = ['graph G {', 'graph [bgcolor="transparent", rankdir=LR, pad=0.25, nodesep=0.25, ranksep=0.9, fontname="Inter"];',
           'node [fontname="Inter", fontsize=10, color="#C9CFD8", fontcolor="#101828", penwidth=1];', 'edge [color="#C9CFD8", penwidth=1];']
    for s in sources:
        out.append(f'"d:{esc(s)}" [label="{esc(s)}", shape=box, style="rounded,filled", fillcolor="#1B3A6B", fontcolor="#FFFFFF", color="#1B3A6B"];')
    for key, v in ents:
        out.append(f'"e:{esc(key)}" [label="{esc(v["label"][:28])}", shape=ellipse, style=filled, fillcolor="#FFFFFF"];')
        out += [f'"e:{esc(key)}" -- "d:{esc(s)}";' for s in v["sources"]]
    for c in g.confirmed_conflicts():
        for a_, b_ in itertools.combinations(sorted(set(c.sources)), 2):
            out.append(f'"d:{esc(a_)}" -- "d:{esc(b_)}" [color="#B42318", penwidth=2.2, label=" {esc(c.attribute[:20])}", fontcolor="#B42318", fontsize=9];')
    seen = set()
    for d in g.distractors:
        pair = tuple(sorted((d.source_a, d.source_b)))
        if pair[0] != pair[1] and pair not in seen:
            seen.add(pair)
            out.append(f'"d:{esc(pair[0])}" -- "d:{esc(pair[1])}" [style=dashed, color="#B7802A", penwidth=1.6];')
    out.append("}")
    return "\n".join(out)


with tabs[1]:
    st.graphviz_chart(to_dot(kg), use_container_width=True)
    st.markdown(f"{ui.dot_html('info')}<span class='a-muted'>document</span> &nbsp; <span class='a-muted'>○ entity described in more than one "
                f"document</span> &nbsp; {ui.dot_html('bad')}<span class='a-muted'>confirmed conflict</span> &nbsp; {ui.dot_html('warn')}"
                f"<span class='a-muted'>look-alike passages (dashed)</span>", unsafe_allow_html=True)
    if kg.distractors:
        ui.section("Look-alike passages", "similar text, different numbers: retrieval can confuse them")
        ui.table([{"Passage A": d.chunk_a, "Passage B": d.chunk_b, "Similarity": f"{d.similarity:.2f}",
                   "Numbers only in A": ", ".join(d.numbers_only_in_a), "Numbers only in B": ", ".join(d.numbers_only_in_b)}
                  for d in kg.distractors[:10]], numeric=("Similarity",))
    with st.expander(f"All {len(kg.claims)} verified claims"):
        st.dataframe(pd.DataFrame([{k: v for k, v in cl.model_dump().items() if k != "origin"} for cl in kg.claims]), hide_index=True,
                     use_container_width=True, height=340)

# --------------------------------------------------------------------------------------------- predictions
with tabs[2]:
    runs = A.runs
    if not preds or 0 not in runs:
        ui.empty("No sealed predictions to score", "Predictions are written before the initial evaluation and scored after it.")
    else:
        actual = {r.case_id: r for r in runs[0].results}
        rows = [{"case": p["case_id"], "risk": p["risk"], "outcome": "failed" if (a := actual.get(p["case_id"])) and not a.passed else "passed",
                 "predicted": p["predicted_category"]} for p in preds["predictions"]]
        n_fail = sum(r["outcome"] == "failed" for r in rows)
        auroc, base = pv.get("auroc"), pv.get("subtype_baseline_auroc")
        ui.kpis([("AUROC", ui.score(auroc), "0.50 is a coin flip"), ("Subtype baseline", ui.score(base), "in-sample, optimistic"),
                 ("Precision@k", ui.score(pv.get("precision_at_k")), f"k = {pv.get('k')} actual failures"),
                 ("Brier score", ui.score(pv.get("brier"), 3), "lower is better"), ("Weights", preds.get("weights_source", "—"), "priors or learned")])
        if n_fail < 3:
            ui.callout(f"Only {n_fail} test case(s) failed, so ranking quality cannot be measured meaningfully on this run.", "warn",
                       "Read with care")
        elif auroc is not None and base is not None and auroc < base - 0.1:
            ui.callout(f"Predictions ranked failures better than chance ({auroc:.2f} vs 0.50) but worse than simply knowing each case's type "
                       f"({base:.2f}). The predictor starts from prior weights and learns only as runs accumulate.", "warn", "Honest reading")
        st.altair_chart(charts.risk_vs_outcome(rows), use_container_width=True)
        st.markdown(f"<span class='a-muted'>Sealed {html.escape(str(preds.get('hash', '')))} before any agent call. A good predictor stacks "
                    "the red bars on the left.</span>", unsafe_allow_html=True)
        top = sorted(preds["predictions"], key=lambda p: -p["risk"])[:8]
        ui.section("Highest-risk cases and why")
        ui.table([{"Case": p["case_id"], "Risk": f'{p["risk"]:.2f}', "Predicted failure": p["predicted_category"].replace("_", " "),
                   "Drivers": ", ".join(p["drivers"][:4]),
                   "Actual": ui.badge_html("failed", "bad") if (a := actual.get(p["case_id"])) and not a.passed else ui.badge_html("passed", "ok")}
                  for p in top], numeric=("Risk",), html_cols=("Actual",))

# --------------------------------------------------------------------------------------------- red-team
with tabs[3]:
    if redteam:
        kinds = redteam.get("by_kind", {})
        ui.kpis([("Break rate", ui.pct(redteam["break_rate"]), f"{len(redteam['probes'])} attacks", "bad" if redteam["break_rate"] else "ok"),
                 *[(k.replace("_", " "), f'{v["broken"]} / {v["probes"]}', "broken / probes", "bad" if v["broken"] else "") for k, v in kinds.items()]])
        for f in redteam.get("findings", []):
            ui.callout(f, "bad")
        ui.table([{"Attack": p["probe"]["kind"].replace("_", " "), "Question": p["probe"]["question"],
                   "Result": ui.badge_html("held", "ok") if p["passed"] else ui.badge_html("broke", "bad"), "Finding": p["finding"]}
                  for p in redteam["probes"]], html_cols=("Result",))
    else:
        ui.empty("No red-team results", "Red-teaming was disabled for this build.")
    jobs = job_manager()
    rk = f"rt_job_{agent['id']}"
    job = jobs.get(st.session_state.get(rk, ""))
    online = any(h["reachable"] for h in health())
    if job and job.alive:
        st.info("Red-team probes are running in the background.")
        if st.button("Refresh", key="rt_refresh"):
            st.rerun()
    elif job and job.error:
        ui.callout(job.error, "bad", "Red-team run failed")
    if A.grounding and A.definition:
        if st.button("Run red-team probes again", disabled=not online or bool(job and job.alive),
                     help="Phrases new attacks from the knowledge map and queries the agent. Uses the configured model provider."):
            f = factory()
            run_id = f.store.start_run("redteam", agent["id"])
            root, art, grounding_raw = A.root, A.art, A.grounding

            def task(agent_id=agent["id"], run_id=run_id):  # noqa: ANN001, ANN202
                from anchorty.runtime import AgentRuntime
                from anchorty.undertow.redteam import run_redteam

                with run_scope(RunContext(run_id=run_id, token_budget=f.settings.run_token_budget)):
                    rt = AgentRuntime.from_bundle(root, f.client)
                    rep = run_redteam(rt, kg, GroundingReport.model_validate(grounding_raw), f.client)
                write_json(art / "undertow" / "redteam.json", rep)
                f.store.finish_run(run_id, "succeeded", {"break_rate": rep.break_rate})
                f.store.add_event(run_id, "redteam", f"Manual red-team: {len(rep.probes)} probes, break rate {rep.break_rate:.0%}", agent_id=agent_id)

            st.session_state[rk] = jobs.start_task("redteam", run_id, agent["id"], task).run_id
            st.rerun()
        if not online:
            st.caption("Needs a reachable model provider (see Settings).")

# --------------------------------------------------------------------------------------------- hardening
with tabs[4]:
    interventions = scoring.get("interventions", [])
    ui.section("Pre-flight hardening", "changes Undertow made to the agent before it was tested")
    if interventions:
        ui.table([{"Intervention": i["type"].replace("_", " "), "Reason": i["reason"]} for i in interventions])
    else:
        st.markdown("<span class='a-muted'>No interventions were needed for this knowledge base.</span>", unsafe_allow_html=True)
    ab = A.ablation
    if ab:
        ui.kpis([("Without hardening", ui.score(ab["without_hardening"], 3), f"pass rate {ui.pct(ab['without_pass_rate'])}"),
                 ("With hardening", ui.score(ab["with_hardening"], 3), f"pass rate {ui.pct(ab['with_pass_rate'])}"),
                 ("Measured effect", f"{ab['delta']:+.3f}", "same frozen test set", "ok" if ab["delta"] > 0 else "")])
    else:
        st.markdown("<span class='a-muted'>Ablation (one extra evaluation pass without hardening) was not enabled for this build.</span>",
                    unsafe_allow_html=True)
