from __future__ import annotations

import pandas as pd
import streamlit as st
from frontend import ui
from frontend.services import agent_paths, health

from anchorty.config import get_settings
from anchorty.llm.client import get_client
from anchorty.persistence import get_store

ui.header("Overview", "Everything the factory has built, tested and learned - computed live from the agent library and audit log.", "ANCHORTY")

store = get_store()
settings = get_settings()
stats = store.overview_stats()
boot = st.session_state.get("_boot") or {}
if boot.get("seed_error"):
    st.warning(f"Demo agents could not be imported: {boot['seed_error']}")
if boot.get("interrupted"):
    st.info(f"{boot['interrupted']} run(s) were interrupted by a restart and are marked as such in the audit log.")

c = st.columns(5)
with c[0]:
    ui.tile("Agents generated", str(stats["agents"]))
with c[1]:
    ui.tile("Evaluated", str(stats["evaluated"]), "have a final scorecard")
with c[2]:
    ui.tile("Need attention", str(stats["attention"]), "failed, interrupted or not fully ready")
with c[3]:
    ui.tile("Evaluation passes", str(stats["eval_runs"]), "full runs of a frozen eval set")
with c[4]:
    ui.tile("LLM calls", f"{stats['llm_calls']:,}", f"{stats['llm_cached']:,} served from cache" if stats["llm_calls"] else "")

st.write("")
left, right = st.columns([3, 2], gap="large")
with right:
    st.subheader("Model connection")
    hs = health()
    for h in hs:
        tone = "ok" if h["reachable"] else ("bad" if h["provider"] == settings.llm_provider else "warn")
        st.markdown(f"{ui.chip_html(h['provider'], tone)} &nbsp; <span class='anc-muted'>{h['detail']}</span>", unsafe_allow_html=True)
    if not any(h["reachable"] for h in hs):
        st.error("No language model is reachable. Add GROQ_API_KEY (see Settings) or start Ollama locally.")
    st.caption(" · ".join(f"{role}: {chain[0]}" for role, chain in get_client().describe_routes().items()))
    if st.button("Re-check connections"):
        health.clear()
        st.rerun()

    st.subheader("Recent activity")
    events = [e for e in store.list_events(limit=300) if e["level"] != "progress"][-12:]
    if not events:
        ui.empty("No activity yet", "Create an agent to see the factory's audit trail here.")
    for e in reversed(events):
        tone = {"error": "bad", "warning": "warn", "success": "ok", "stage": "accent"}.get(e["level"], "neutral")
        st.markdown(f"{ui.chip_html(e['stage'], tone)} <span class='anc-muted'>{ui.ago(e['ts'])}</span><br/>{e['message']}", unsafe_allow_html=True)

with left:
    st.subheader("Recent agents")
    agents = store.list_agents()
    if not agents:
        ui.empty("The library is empty", "Use Create Agent to build your first agent from a brief and a folder of documents.")
    else:
        rows = [
            {"Agent": a["name"], "Status": a["status"], "Version": a["current_version"], "Final score": a["final_score"],
             "Readiness": (a["readiness"] or "").replace("_", " "), "Origin": a["origin"], "Updated": ui.ago(a["updated_at"])}
            for a in agents[:12]
        ]
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True,
                     column_config={"Final score": st.column_config.ProgressColumn("Final score", min_value=0, max_value=1, format="%.2f")})

    st.subheader("Recent test results")
    shown = 0
    for a in agents:
        _, art = agent_paths(a)
        sc = ui.load_json(art / "scorecard.json")
        if not sc:
            continue
        shown += 1
        fb = ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in sc["final_failure_breakdown"].items()) or "no failures"
        st.markdown(
            f"<div class='anc-card'><h4>{a['name']} {ui.readiness_html(sc['readiness']['status'])}</h4>"
            f"<span class='anc-muted'>{sc['eval_cases']} generated cases · {len(sc['iterations'])} evaluation pass(es) · "
            f"score {ui.score(sc['initial_score'])} → <b>{ui.score(sc['final_score'])}</b> · pass rate {ui.pct(sc['final_pass_rate'])} · {fb}</span></div>",
            unsafe_allow_html=True,
        )
        if shown >= 4:
            break
    if not shown:
        ui.empty("No evaluated agents yet", "Scorecards appear here after the factory finishes a run.")

    st.subheader("Document processing")
    docs_rows = []
    for a in agents[:8]:
        _, art = agent_paths(a)
        for d in ui.load_json(art / "documents_manifest.json") or []:
            docs_rows.append({"Agent": a["name"], "File": d["filename"], "Type": d["kind"], "Status": d["status"],
                              "Characters": d["chars"], "Issue": d.get("error") or "; ".join(d.get("warnings", []))})
    if docs_rows:
        df = pd.DataFrame(docs_rows)
        st.caption(f"{len(df)} documents processed · {int((df['Status'] != 'ok').sum())} with problems")
        st.dataframe(df, hide_index=True, use_container_width=True, height=min(320, 38 + 35 * len(df)))
    else:
        ui.empty("No documents processed yet", "Uploaded documents and their extraction status are listed here.")
