from __future__ import annotations

import html

import pandas as pd
import streamlit as st
from frontend import charts, ui
from frontend.data import Artifacts
from frontend.services import agent_picker

from anchorty.config import get_settings

ui.page_header("Optimization", "The critic-optimizer loop, iteration by iteration: what failed, the evidence-based diagnosis, the targeted "
               "change, and whether the score on the frozen test set moved. A change survives only if the score does not drop.",
               "Quality / Optimization")
agent = agent_picker()
if agent is None:
    ui.empty("No optimisation runs yet", "The optimiser runs after an agent's initial evaluation.")
    st.stop()
A = Artifacts(agent)
ui.agent_banner(agent, A.scorecard)
log, sc = A.iteration_log, A.scorecard
if not log:
    ui.empty("No iteration log for this agent", "Its build stopped before the optimisation stage; the Reports page explains why.")
    st.stop()
threshold = get_settings().pass_threshold

delta = log["final_score"] - log["initial_score"]
ui.kpis([
    ("Initial score", ui.score(log["initial_score"], 3), "iteration 0"),
    ("Final score", ui.score(log["final_score"], 3), f"{delta:+.3f} after optimisation", ui.score_tone(log["final_score"], threshold)),
    ("Iterations", f"{len(log['iterations'])} / {log['max_iterations']}", "hard cap of three"),
    ("Kept version", f"v{log['best_version']}", f"test set {log['eval_set_hash'][:8]} unchanged throughout"),
])
ui.callout(log["stop_reason"], "info", "Why the loop stopped")

if len(sc.get("iterations", [])) >= 1:
    ui.section("Score across evaluation passes", f"same frozen test set every time · dashed line: threshold {threshold:.0%}")
    st.altair_chart(charts.score_trend(sc["iterations"], threshold), use_container_width=True)

if not log["iterations"]:
    ui.empty("No iterations were run", log["stop_reason"])
for it in log["iterations"]:
    applied = it.get("score_after") is not None
    tone, label = ("ok", "accepted") if it["accepted"] else (("bad", "rejected and reverted") if applied else ("neutral", "not applied"))
    ui.section(f"Iteration {it['iteration']}", f"v{it['version_before']} → v{it.get('version_after') or '—'}")
    after = ui.score(it.get("score_after"), 3)
    cats = ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in it["failure_categories"].items())
    st.markdown(f"{ui.badge_html(label, tone)} &nbsp;score <b>{it['score_before']:.3f} → {after}</b> · {len(it['failed_case_ids'])} failing "
                f"case(s): {html.escape(cats)}", unsafe_allow_html=True)
    st.markdown(f"<span class='a-muted'>{html.escape(it['decision'])}</span>", unsafe_allow_html=True)
    a, b = st.columns([1, 1.25], gap="large")
    with a:
        st.markdown("**Diagnosis**")
        if it["diagnosis"]:
            st.dataframe(pd.DataFrame([{k: v for k, v in d.items() if k in ("case_id", "category", "cause", "best_rank", "best_similarity")}
                                       for d in it["diagnosis"]]), hide_index=True, use_container_width=True,
                         height=min(300, 40 + 35 * len(it["diagnosis"])))
        else:
            st.markdown("<span class='a-muted'>No diagnosis recorded.</span>", unsafe_allow_html=True)
    with b:
        st.markdown("**Targeted changes**")
        if not it["changes"]:
            st.markdown("<span class='a-muted'>No change was proposed.</span>", unsafe_allow_html=True)
        for ch in it["changes"]:
            st.markdown(f"<span class='a-mono'>{html.escape(ch['path'])}</span> <span class='a-muted'>· {html.escape(ch['component'])}</span><br/>"
                        f"{html.escape(ch['reason'])}<br/><span class='a-muted'>targets {html.escape(', '.join(ch['addresses_cases'][:8]))}</span>",
                        unsafe_allow_html=True)
            with st.expander("Before → after"):
                st.code(f"BEFORE\n{ch['before']}\n\nAFTER\n{ch['after']}", language="text", wrap_lines=True)
    if it.get("fixed_cases") or it.get("regressed_cases"):
        st.markdown(f"<span class='a-muted'>Fixed: {', '.join(it['fixed_cases']) or 'none'} · Regressed: {', '.join(it['regressed_cases']) or 'none'} · "
                    f"{it.get('tokens_used', 0):,} tokens · {it.get('duration_s', 0)} s</span>", unsafe_allow_html=True)

t = A.tournament
if t:
    ui.section("Prompt tournament", "candidate system prompts scored on a subset of the frozen test set before optimisation")
    ui.table([{"Candidate": c["candidate"].replace("_", " ") + (" (winner)" if c["candidate"] == t.get("winner") else ""),
               "Strategy": c.get("strategy", ""), "Score": f'{c["score"]:.3f}', "Pass rate": ui.pct(c.get("pass_rate")),
               "Tokens": f'{c.get("tokens", 0):,}'} for c in t["candidates"]], numeric=("Score", "Pass rate", "Tokens"))
