from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st
from frontend import ui
from frontend.services import agent_picker

ui.header("Optimization History", "Each critic–optimizer iteration: what failed, the diagnosis, the targeted change, and whether the score on the frozen eval set improved.", "Quality")
agent = agent_picker()
if agent is None:
    ui.empty("No optimisation runs yet", "The optimiser runs after the initial evaluation.")
    st.stop()
art = Path(agent["root_dir"]) / "artifacts"
log = ui.load_json(art / "iteration_log.json")
sc = ui.load_json(art / "scorecard.json") or {}
if not log:
    ui.empty("No iteration log", "This agent has not reached the optimisation stage.")
    st.stop()

c = st.columns(4)
with c[0]:
    ui.tile("Initial score", ui.score(log["initial_score"], 3))
with c[1]:
    ui.tile("Final score", ui.score(log["final_score"], 3), f"{log['final_score'] - log['initial_score']:+.3f}")
with c[2]:
    ui.tile("Iterations", f"{len(log['iterations'])} / {log['max_iterations']}", "hard cap of 3")
with c[3]:
    ui.tile("Best version", f"v{log['best_version']}", f"eval set {log['eval_set_hash'][:8]}")
st.info(f"Stop reason: {log['stop_reason']}")

if sc.get("iterations"):
    df = pd.DataFrame([{"iteration": i["iteration"], "score": i["score"], "pass rate": i["pass_rate"]} for i in sc["iterations"]]).set_index("iteration")
    st.line_chart(df, height=220)

for it in log["iterations"]:
    tone = "ok" if it["accepted"] else ("bad" if it.get("score_after") is not None else "neutral")
    label = "accepted" if it["accepted"] else ("rejected - reverted" if it.get("score_after") is not None else "not applied")
    after = ui.score(it.get("score_after"), 3)
    st.markdown(f"### Iteration {it['iteration']} {ui.chip_html(label, tone)}", unsafe_allow_html=True)
    st.markdown(f"v{it['version_before']} → v{it.get('version_after') or '—'} · score {it['score_before']:.3f} → {after} · "
                f"{len(it['failed_case_ids'])} failing case(s): " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in it["failure_categories"].items()))
    st.caption(it["decision"])
    a, b = st.columns([1, 1.25], gap="large")
    with a:
        st.markdown("**Diagnosis**")
        if it["diagnosis"]:
            st.dataframe(pd.DataFrame([{k: v for k, v in d.items() if k in ("case_id", "category", "cause", "best_rank", "best_similarity")} for d in it["diagnosis"]]),
                         hide_index=True, use_container_width=True, height=min(300, 40 + 35 * len(it["diagnosis"])))
    with b:
        st.markdown("**Targeted changes**")
        for ch in it["changes"]:
            st.markdown(f"`{ch['path']}` <span class='anc-muted'>({ch['component']})</span>", unsafe_allow_html=True)
            st.markdown(f"{ch['reason']}  \n<span class='anc-muted'>targets {', '.join(ch['addresses_cases'][:8])}</span>", unsafe_allow_html=True)
            with st.expander("before → after"):
                st.code(f"BEFORE:\n{ch['before']}\n\nAFTER:\n{ch['after']}", language="text", wrap_lines=True)
    if it.get("fixed_cases") or it.get("regressed_cases"):
        st.markdown(f"Fixed: {', '.join(it['fixed_cases']) or 'none'} · Regressed: {', '.join(it['regressed_cases']) or 'none'} · "
                    f"{it.get('tokens_used', 0):,} tokens · {it.get('duration_s', 0)} s")
    ui.rule()
if not log["iterations"]:
    ui.empty("No iterations were needed or possible", log["stop_reason"])
