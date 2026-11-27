from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st
from frontend import ui
from frontend.services import agent_picker, factory, job_manager

from anchorty.pipeline.library import export_bundle_zip

ui.header("Reports", "The honest quality report for each agent, every artifact behind it, and the regression and human-baseline studies.", "Quality")
agent = agent_picker()
if agent is None:
    ui.empty("No reports yet", "A quality report is written at the end of every factory run.")
    st.stop()
root = Path(agent["root_dir"])
art = root / "artifacts"
tabs = st.tabs(["Quality report", "Artifacts", "Regression mode", "Human baseline"])

with tabs[0]:
    rep = art / "quality_report.md"
    if rep.exists():
        text = rep.read_text(encoding="utf-8")
        st.download_button("Download quality_report.md", text, file_name=f"{agent['id']}_quality_report.md")
        st.markdown(text)
    else:
        ui.empty("No report yet", "The run has not reached the reporting stage.")

with tabs[1]:
    files = sorted(p for p in art.rglob("*") if p.is_file())
    st.download_button("Download everything (.zip)", export_bundle_zip(root), file_name=f"{agent['id']}_bundle.zip", mime="application/zip", type="primary")
    st.dataframe(pd.DataFrame([{"Artifact": str(p.relative_to(art)), "Size (KB)": round(p.stat().st_size / 1024, 1)} for p in files]), hide_index=True, use_container_width=True)
    pick = st.selectbox("Preview artifact", [str(p.relative_to(art)) for p in files])
    if pick:
        p = art / pick
        st.download_button(f"Download {p.name}", p.read_bytes(), file_name=p.name)
        if p.suffix == ".json":
            st.json(ui.load_json(p), expanded=False)
        else:
            st.code(p.read_text(encoding="utf-8")[:20000], language="markdown", wrap_lines=True)

jobs = job_manager()


def job_status(key: str) -> None:
    job = jobs.get(st.session_state.get(key, ""))
    if job and job.alive:
        st.info("Running… this page shows the result when it finishes.")
        if st.button("Refresh", key=key + "_r"):
            st.rerun()
    elif job and job.error:
        st.error(job.error)


with tabs[2]:
    st.markdown("When documents change, ANCHORTY regenerates the agent from the same requirements and re-runs the **old frozen eval set**. "
                "Each broken case is classified as a real regression or as a test made stale by the document change.")
    job_status("reg_job")
    ups = st.file_uploader("Updated document set (all files)", accept_multiple_files=True, key="reg_up")
    if st.button("Run regression", disabled=not ups or not (art / "eval_set.json").exists()):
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
    for p in sorted((art / "regression").glob("regression_*.json"), reverse=True):
        r = ui.load_json(p)
        st.markdown(f"**{r['timestamp']}** · v{r['old_version']} → v{r['new_version']} · score {r['score_before']:.3f} → {r['score_after']:.3f} · "
                    f"regressions {len(r['regressions'])} · stale tests {len(r['stale_tests'])} · fixed {len(r['fixed'])}")
        st.dataframe(pd.DataFrame(r["cases"])[["case_id", "subtype", "before", "after", "stale", "verdict", "failure_after"]], hide_index=True, use_container_width=True)

with tabs[3]:
    st.markdown("Upload a **hand-written** agent definition (with `meta.authored_by: \"human\"`) to compare it with the factory's agent on the same frozen eval set.")
    job_status("base_job")
    up = st.file_uploader("Human-authored agent_definition.json", type=["json"], key="base_up")
    if st.button("Run comparison", disabled=up is None):
        f = factory()
        tmp = Path(tempfile.mkdtemp(prefix="anchorty_base_")) / "human.json"
        tmp.write_bytes(up.getvalue())

        def task(agent_id=agent["id"], tmp=tmp):  # noqa: ANN001, ANN202
            from anchorty.pipeline.extras import run_baseline

            return run_baseline(f, agent_id, tmp)

        st.session_state["base_job"] = jobs.start_task("baseline", f.store.start_run("baseline-ui", agent["id"]), agent["id"], task).run_id
        st.rerun()
    cmp = ui.load_json(art / "baseline" / "baseline_comparison.json")
    if cmp:
        a, b = st.columns(2)
        with a:
            ui.tile("Factory agent", ui.score(cmp["factory"]["score"], 3), f"pass rate {ui.pct(cmp['factory']['pass_rate'])}")
        with b:
            ui.tile("Human baseline", ui.score(cmp["human"]["score"], 3), f"pass rate {ui.pct(cmp['human']['pass_rate'])}")
        st.markdown(f"**Factory wins:** {len(cmp['factory_wins'])} · **Human wins:** {len(cmp['human_wins'])}")
        st.dataframe(pd.DataFrame(cmp["factory_wins"] + cmp["human_wins"]), hide_index=True, use_container_width=True)
        st.caption(cmp["caveat"])
