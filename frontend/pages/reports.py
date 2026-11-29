from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st
from frontend import ui
from frontend.data import Artifacts
from frontend.services import agent_picker, factory, health, job_manager

from anchorty.pipeline.library import export_bundle_zip

ui.page_header("Reports", "The quality report each build ends with: what still fails and why, the readiness verdict, and every artifact "
               "behind it. Regression mode and the human-baseline comparison run from here.", "Quality / Reports")
agent = agent_picker()
if agent is None:
    ui.empty("No reports yet", "A quality report is written at the end of every factory run.")
    st.stop()
A = Artifacts(agent)
sc = A.scorecard
ui.agent_banner(agent, sc)
jobs = job_manager()
online = any(h["reachable"] for h in health())

if A.halt:
    h = A.halt
    ui.callout(f"{h['summary']} {h['retry_hint']}", "warn", f"This build stopped during {h['stage'].replace('_', ' ')}")

rd = sc.get("readiness")
if rd:
    budget = sc.get("budget", {})
    ui.kpis([
        ("Readiness", rd["status"].replace("_", " "), f"{len(rd.get('blocking_reasons', []))} blocking · {len(rd.get('caveats', []))} caveats",
         ui.READINESS_TONE.get(rd["status"], "")),
        ("Final score", ui.score(sc.get("final_score")), f"from {ui.score(sc.get('initial_score'))}", ui.score_tone(sc.get("final_score"))),
        ("Pass rate", ui.pct(sc.get("final_pass_rate")), f"{sc.get('eval_cases', '—')} generated cases"),
        ("Tokens", f"{budget.get('tokens_used', 0):,}", f"{budget.get('calls', 0)} calls · {budget.get('cached_calls', 0)} cached"),
        ("Build time", f"{budget.get('wall_clock_s', 0) / 60:.0f} min" if budget.get("wall_clock_s") else "—",
         "fallback provider used" if budget.get("fallback_used") else "primary provider only"),
    ])

tabs = st.tabs(["Quality report", "Artifacts", "Human baseline", "Regression mode"])


def job_panel(key: str) -> bool:
    job = jobs.get(st.session_state.get(key, ""))
    if job and job.alive:
        st.info("Running in the background; this panel shows the result when it finishes.")
        if st.button("Refresh", key=key + "_refresh"):
            st.rerun()
        return True
    if job and job.error:
        ui.callout(job.error, "bad", "Run failed")
    return False


with tabs[0]:
    text = A.report_md
    if text:
        st.download_button("Download quality_report.md", text, file_name=f"{agent['id']}_quality_report.md", icon=":material/download:")
        with st.container(border=True):
            st.markdown(text)
    else:
        ui.empty("No report yet", "The run has not reached the reporting stage.")

with tabs[1]:
    files = A.files()
    if not files:
        ui.empty("No artifacts", "Nothing has been written for this agent yet.")
    else:
        st.download_button("Download all artifacts (.zip)", export_bundle_zip(A.root), file_name=f"{agent['id']}_bundle.zip",
                           mime="application/zip", type="primary", icon=":material/folder_zip:")
        a, b = st.columns([1, 1.4], gap="large")
        with a:
            st.dataframe(pd.DataFrame([{"Artifact": str(p.relative_to(A.art)), "KB": round(p.stat().st_size / 1024, 1)} for p in files]),
                         hide_index=True, use_container_width=True, height=420)
        with b:
            pick = st.selectbox("Preview", [str(p.relative_to(A.art)) for p in files])
            p = A.art / pick
            st.download_button(f"Download {p.name}", p.read_bytes(), file_name=p.name, icon=":material/download:")
            if p.suffix == ".json":
                st.json(ui.load_json(p), expanded=1)
            else:
                st.code(p.read_text(encoding="utf-8")[:20000], language="markdown", wrap_lines=True)

with tabs[2]:
    st.markdown("A **hand-written** agent definition (`meta.authored_by: \"human\"`) is scored on this agent's own frozen test set, case by "
                "case, to show where the factory beats a human and where it loses.")
    cmp = A.baseline
    if cmp:
        ui.kpis([("Factory agent", ui.score(cmp["factory"]["score"], 3), f"pass rate {ui.pct(cmp['factory']['pass_rate'])}"),
                 ("Human baseline", ui.score(cmp["human"]["score"], 3), f"pass rate {ui.pct(cmp['human']['pass_rate'])}"),
                 ("Factory wins", str(len(cmp["factory_wins"])), "cases only the factory passed"),
                 ("Human wins", str(len(cmp["human_wins"])), "cases only the human passed")])
        rows = [{"Case": w["case_id"], "Type": w["subtype"].replace("_", " "), "Winner": "factory", "Loser's failure": (w.get("human_failure") or "")}
                for w in cmp["factory_wins"]] + [{"Case": w["case_id"], "Type": w["subtype"].replace("_", " "), "Winner": "human",
                                                   "Loser's failure": (w.get("factory_failure") or "")} for w in cmp["human_wins"]]
        if rows:
            ui.table(rows)
        ui.callout(cmp["caveat"], "warn")
    running = job_panel("base_job")
    up = st.file_uploader("Human-authored agent_definition.json", type=["json"], key="base_up")
    if st.button("Run comparison", disabled=up is None or running or not online or A.eval_set is None,
                 help="One evaluation pass of the human agent on the frozen test set (about 40k tokens)."):
        f = factory()
        tmp = Path(tempfile.mkdtemp(prefix="anchorty_base_")) / "human.json"
        tmp.write_bytes(up.getvalue())

        def task(agent_id=agent["id"], tmp=tmp):  # noqa: ANN001, ANN202
            from anchorty.pipeline.extras import run_baseline

            return run_baseline(f, agent_id, tmp)

        st.session_state["base_job"] = jobs.start_task("baseline", f.store.start_run("baseline-ui", agent["id"]), agent["id"], task).run_id
        st.rerun()
    if not online:
        st.caption("Needs a reachable model provider (see Settings).")

with tabs[3]:
    st.markdown("When documents change, Anchorty regenerates the agent from the same requirements and re-runs the **old frozen test set**. "
                "Each newly failing case is classified as a real regression or as a test the document change made stale.")
    for r in A.regressions:
        ui.section(f"Regression run {r['timestamp']}", f"v{r['old_version']} → v{r['new_version']}")
        ui.kpis([("Score", f"{r['score_before']:.3f} → {r['score_after']:.3f}", "old test set on the regenerated agent"),
                 ("Regressions", str(len(r["regressions"])), "real breakages", "bad" if r["regressions"] else "ok"),
                 ("Stale tests", str(len(r["stale_tests"])), "made obsolete by the new documents"), ("Fixed", str(len(r["fixed"])), "now pass")])
        st.dataframe(pd.DataFrame(r["cases"])[["case_id", "subtype", "before", "after", "stale", "verdict", "failure_after"]],
                     hide_index=True, use_container_width=True)
    running = job_panel("reg_job")
    ups = st.file_uploader("Updated document set (upload every file)", accept_multiple_files=True, key="reg_up")
    if st.button("Run regression", disabled=not ups or running or not online or A.eval_set is None):
        f = factory()
        tmp = Path(tempfile.mkdtemp(prefix="anchorty_reg_"))
        for u in ups:
            (tmp / Path(u.name).name).write_bytes(u.getvalue())

        def task(agent_id=agent["id"], tmp=tmp):  # noqa: ANN001, ANN202
            from anchorty.pipeline.extras import run_regression

            try:
                return run_regression(f, agent_id, tmp)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)

        st.session_state["reg_job"] = jobs.start_task("regression", f.store.start_run("regression-ui", agent["id"]), agent["id"], task).run_id
        st.rerun()
    if not online:
        st.caption("Needs a reachable model provider (see Settings).")
