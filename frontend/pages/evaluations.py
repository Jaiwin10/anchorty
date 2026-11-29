from __future__ import annotations

import html

import pandas as pd
import streamlit as st
from frontend import charts, ui
from frontend.data import Artifacts
from frontend.services import agent_picker

from anchorty.config import get_settings

ui.page_header("Evaluations", "The frozen, auto-generated test set and how every case was scored: the evidence retrieved, the facts "
               "expected, what the agent said, and why the judge passed or failed it.", "Quality / Evaluations")
agent = agent_picker()
if agent is None:
    ui.empty("Nothing evaluated yet", "Evaluation results appear once a build reaches its initial testing stage.")
    st.stop()
A = Artifacts(agent)
ui.agent_banner(agent, A.scorecard)
es, runs = A.eval_set, A.runs
if not es or not runs:
    ui.empty("No evaluation results for this agent", "Its build stopped before testing; the Reports page explains why.")
    st.stop()
threshold = get_settings().pass_threshold
cases = {c.case_id: c for c in es.cases}

its = sorted(runs)
if len(its) > 1:
    it = st.segmented_control("Evaluation pass", its, default=its[-1], format_func=lambda i: f"Iteration {i} · v{runs[i].agent_version}",
                              key="ev_iter") or its[-1]
else:
    it = its[0]
run = runs[it]
passed = sum(r.passed for r in run.results)
ui.kpis([
    ("Score", ui.score(run.score), "mean case score", ui.score_tone(run.score, threshold)),
    ("Pass rate", ui.pct(run.pass_rate), f"{passed} of {len(run.results)} cases"),
    ("Failures", str(len(run.results) - passed), ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in run.failure_breakdown.items()) or "none",
     "bad" if passed < len(run.results) else "ok"),
    ("LLM judge calls", str(run.judge_calls), "only where deterministic checks were inconclusive"),
    ("Test set", f"{len(es.cases)} cases", f"frozen · {es.frozen_hash[:8]}"),
])

left, right = st.columns([1.15, 1], gap="large")
with left:
    ui.section("Pass rate by category", f"dashed line: pass threshold {threshold:.0%}")
    st.altair_chart(charts.category_pass_rates(run.by_category, threshold), use_container_width=True)
with right:
    ui.section("Why cases failed", "one category per failure, assigned by the judge")
    if run.failure_breakdown:
        st.altair_chart(charts.failure_mix(run.failure_breakdown), use_container_width=True)
    else:
        st.markdown("<span class='a-muted'>Every case passed in this evaluation pass.</span>", unsafe_allow_html=True)
    st.markdown("<span class='a-muted'><b>retrieval miss</b> evidence never retrieved · <b>prompt defect</b> evidence retrieved, answer wrong · "
                "<b>hallucination</b> unsupported claims · <b>wrong refusal</b> declined an answerable question or answered a forbidden one</span>",
                unsafe_allow_html=True)

gen = es.generation_report
with st.expander(f"How the test set was generated · {gen.get('accepted', len(es.cases))} accepted, {gen.get('rejected', 0)} rejected by verification"):
    st.markdown("Prompts: " + ", ".join(f"`{k}` @ `{v}`" for k, v in gen.get("prompts", {}).items()))
    st.markdown(f"<span class='a-muted'>{html.escape(str(gen.get('verification_policy', '')))}</span>", unsafe_allow_html=True)
    if gen.get("rejections"):
        st.dataframe(pd.DataFrame(gen["rejections"]), hide_index=True, use_container_width=True, height=220)

ui.section("Cases", "filter, then select a row to inspect it")
f1, f2, f3 = st.columns([1.2, 1, 1.2])
cat = f1.multiselect("Category", sorted({r.category for r in run.results}), placeholder="All categories")
outcome = f2.segmented_control("Outcome", ["All", "Passed", "Failed"], default="All", key="ev_outcome") or "All"
fcat = f3.multiselect("Failure type", sorted({r.failure_category for r in run.results if r.failure_category}), placeholder="All failures")
rows = [r for r in run.results if (not cat or r.category in cat) and (outcome == "All" or (outcome == "Passed") == r.passed)
        and (not fcat or r.failure_category in fcat)]
if not rows:
    ui.empty("No cases match these filters", "Clear a filter to see more cases.")
    st.stop()
df = pd.DataFrame([{"Case": r.case_id, "Type": r.subtype.replace("_", " "), "Question": r.question, "Result": "pass" if r.passed else "fail",
                    "Score": r.score, "Failure": (r.failure_category or "").replace("_", " "), "Judged by": "LLM + checks" if r.judge_used else "checks"}
                   for r in rows])
event = st.dataframe(df, hide_index=True, use_container_width=True, height=min(420, 38 + 35 * len(rows)), on_select="rerun",
                     selection_mode="single-row", key="ev_table",
                     column_config={"Score": st.column_config.ProgressColumn("Score", min_value=0, max_value=1, format="%.2f"),
                                    "Question": st.column_config.TextColumn(width="large")})
sel = event.selection.rows[0] if event and event.selection.rows else None
r = rows[sel] if sel is not None and sel < len(rows) else next((x for x in rows if not x.passed), rows[0])
case = cases[r.case_id]

ui.section(f"{r.case_id} · {r.subtype.replace('_', ' ')}", "selected case" if sel is not None else "first failing case shown; select a row to change")
st.markdown(f"{ui.badge_html('passed' if r.passed else 'failed', 'ok' if r.passed else 'bad')} &nbsp;<b>{html.escape(r.question)}</b>",
            unsafe_allow_html=True)
st.markdown(f"<span class='a-muted'>Expected behaviour: {case.expected_behavior.replace('_', ' ')} · generated by {html.escape(case.generated_by)}</span>",
            unsafe_allow_html=True)
a, b = st.columns(2, gap="large")
with a:
    st.markdown("**Expected facts**")
    for fc in r.fact_checks:
        mark = ui.badge_html("covered", "ok") if fc.covered else ui.badge_html("missing", "bad")
        st.markdown(f"{mark} {html.escape(fc.fact)}<br/><span class='a-muted'>deterministic support {fc.deterministic_support:.2f} · judge "
                    f"{fc.judge_status}{' · quote verified' if fc.judge_quote_verified else ''}</span>", unsafe_allow_html=True)
    if not r.fact_checks and case.expected_facts:
        for fct in case.expected_facts:
            st.markdown(f"- {fct}")
    if case.false_premise:
        st.markdown(f"**Planted false premise:** {case.false_premise}")
    if case.supporting_quotes:
        st.markdown("**Source evidence the case was built from**")
        for qte, src in zip(case.supporting_quotes, case.expected_sources * 2, strict=False):
            ui.quote(qte, src)
    if r.failure_reasons:
        ui.callout(" · ".join(r.failure_reasons), "bad", "Why it failed")
with b:
    st.markdown("**Agent answer**")
    if r.answer:
        st.markdown(r.answer.answer)
        if r.answer.refused:
            st.markdown(ui.badge_html("declined", "warn"), unsafe_allow_html=True)
        for ci in r.answer.citations:
            ui.quote(ci.quote or "(no quote)", f"{ci.source} {ci.chunk_id or ''}")
    else:
        ui.callout(r.runtime_error or "No answer was produced.", "bad")
    checks = [("grounded", r.grounded), ("citations valid", r.citations_valid), ("expected source retrieved", r.expected_source_retrieved)]
    st.markdown(" ".join(ui.badge_html(f"{k}: {'yes' if v else 'no'}", "ok" if v else "bad") for k, v in checks)
                + (f" {ui.badge_html('numbers not in evidence: ' + ', '.join(r.unsupported_numbers), 'bad')}" if r.unsupported_numbers else ""),
                unsafe_allow_html=True)
    if r.judge:
        with st.expander("Judge verdict and bias control"):
            st.json(r.judge.model_dump(), expanded=False)
            st.caption(f"Order-reversal check: {r.bias_control.note or 'no disagreement, no reversal needed'}")
with st.expander(f"Retrieved evidence · {len(r.retrieved)} passages"):
    st.dataframe(pd.DataFrame([x.model_dump() for x in r.retrieved]), hide_index=True, use_container_width=True)
