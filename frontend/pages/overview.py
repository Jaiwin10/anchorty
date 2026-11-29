from __future__ import annotations

import html

import streamlit as st
from frontend import ui
from frontend.data import Artifacts
from frontend.services import health

from anchorty.config import get_settings
from anchorty.llm.client import get_client
from anchorty.persistence import get_store

ui.page_header(
    "Overview",
    "Anchorty turns a one-paragraph brief and a folder of documents into a tested agent: it interviews the requester, checks what the "
    "documents can support, generates the agent and its own test set, judges every answer, repairs what failed, and reports honestly.",
    "Workspace",
)

store, settings = get_store(), get_settings()
boot = st.session_state.get("_boot") or {}
if boot.get("seed_error"):
    ui.callout(f"Demo agents could not be imported: {boot['seed_error']}", "bad", "Demo import failed")
if boot.get("interrupted"):
    ui.callout(f"{boot['interrupted']} run(s) were interrupted by a server restart; they are marked as interrupted in the audit log.", "warn")

agents = store.list_agents()
hs = health()
primary = next((h for h in hs if h["provider"] == settings.llm_provider), None)
connected = bool(primary and primary["reachable"])
ready = sum(a["readiness"] == "ready" for a in agents)
caveats = sum(a["readiness"] == "ready_with_caveats" for a in agents)
not_ready = sum(a["readiness"] == "not_ready" for a in agents)
stats = store.overview_stats()
ui.kpis([
    ("Agents", str(len(agents)), f"{sum(a['origin'] == 'demo' for a in agents)} stored demonstrations"),
    ("Readiness", f"{ready} · {caveats} · {not_ready}", "ready · with caveats · not ready"),
    ("Evaluation passes", str(stats["eval_runs"]), "full runs of a frozen test set"),
    ("Model provider", "connected" if connected else "offline", f"{settings.llm_provider}: {primary['detail'][:48] if primary else 'not configured'}",
     "ok" if connected else "warn"),
])

ui.section("How a brief becomes an agent", "the stages every build runs, in order")
ui.flow([
    ("01 · intake", "Interview the brief", "Reads the brief and documents, asks at most five questions, writes a requirements document."),
    ("02 · groundability", "Check the documents", "Every requested topic is verified against verbatim quotes; gaps become refusal rules."),
    ("03 · generation", "Draft the agent", "System prompt, chunking, retrieval and an output contract; tools only when the brief asks for them."),
    ("04 · evaluation", "Write its own exam", "20+ cases generated from the documents, each verified against its source, then frozen."),
    ("05 · judge", "Score every answer", "Deterministic checks first; a different-family LLM judge with order-reversal and verbosity probes."),
    ("06 · optimise", "Repair what failed", "Each failure is classified and gets a targeted fix, kept only if the frozen score does not drop. Max 3."),
    ("07 · undertow", "Predict and attack", "Maps contradictions and look-alike passages, predicts failures before testing, red-teams the result."),
    ("08 · report", "Report honestly", "What still fails and why, a readiness gate, judge reliability and cost - not just a score."),
])

left, right = st.columns([1.75, 1], gap="large")
with left:
    ui.section("Agents", f"{len(agents)} in the library")
    if not agents:
        ui.empty("The library is empty", "Create an agent from a brief and documents, or restart the app to re-import the two demonstration agents.")
    else:
        rows = []
        for a in agents[:10]:
            sc = Artifacts(a).scorecard
            rows.append({
                "Agent": f"<b>{html.escape(a['name'])}</b><br/><span class='a-mono a-muted'>{html.escape(a['id'][:34])}</span>",
                "Source": "demo run" if a["origin"] == "demo" else "live build",
                "Readiness": ui.readiness_html(a["readiness"]) if a["final_score"] is not None else ui.status_html(a["status"]),
                "Final score": ui.bar_html(a["final_score"]),
                "Pass rate": ui.pct(sc.get("final_pass_rate")),
                "Cases": str(sc.get("eval_cases", "—")),
                "Updated": ui.ago(a["updated_at"]),
            })
        ui.table(rows, numeric=("Pass rate", "Cases"), html_cols=("Agent", "Readiness", "Final score"))
    c1, c2, c3 = st.columns(3)
    c1.page_link("frontend/pages/walkthrough.py", label="Guided walkthrough", icon=":material/route:")
    c2.page_link("frontend/pages/create_agent.py", label="Create an agent", icon=":material/add_box:")
    c3.page_link("frontend/pages/runtime.py", label="Chat with an agent", icon=":material/forum:")

with right:
    ui.section("System health")
    for h in hs:
        tone = "ok" if h["reachable"] else ("bad" if h["provider"] == settings.llm_provider else "neutral")
        role = "primary" if h["provider"] == settings.llm_provider else "fallback"
        st.markdown(f"{ui.dot_html(tone)}<b>{h['provider']}</b> <span class='a-muted'>· {role} · {html.escape(h['detail'][:80])}</span>",
                    unsafe_allow_html=True)
    if not connected:
        ui.callout("Stored demonstration results stay fully browsable. Building or chatting needs a model: add GROQ_API_KEY "
                   "(see Settings) or start Ollama.", "warn")
    routes = get_client().describe_routes()
    st.markdown("<div class='a-muted' style='margin-top:.4rem'>" + "<br/>".join(
        f"{r}: <span class='a-mono'>{html.escape(c[0])}</span>" for r, c in routes.items()) + "</div>", unsafe_allow_html=True)
    if st.button("Re-check connections", key="ov_recheck"):
        health.clear()
        st.rerun()

    ui.section("Recent activity")
    events = [e for e in store.list_events(limit=300) if e["level"] not in ("progress", "stage")][-8:]
    if not events:
        st.markdown("<span class='a-muted'>No activity yet. Every factory decision is recorded here as it happens.</span>", unsafe_allow_html=True)
    for e in reversed(events):
        tone = {"error": "bad", "warning": "warn", "success": "ok"}.get(e["level"], "neutral")
        msg = e["message"] if len(e["message"]) < 150 else e["message"][:147] + "…"
        st.markdown(f"<div style='margin:.1rem 0 .55rem'>{ui.dot_html(tone)}<span class='a-mono a-muted'>{e['stage']} · {ui.ago(e['ts'])}</span>"
                    f"<br/><span style='font-size:.86rem'>{html.escape(msg)}</span></div>", unsafe_allow_html=True)
