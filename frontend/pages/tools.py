from __future__ import annotations

import html
import json
from pathlib import Path

import streamlit as st
from frontend import ui
from frontend.services import agents_with_artifacts

from anchorty.document_processing.loaders import load_folder
from anchorty.tools import ToolContext, ToolError, get_tool, load_registry

ui.page_header("Tool registry", "The only actions a generated agent can take. Each tool has validated input and output schemas and "
               "declared permissions; the generator attaches a tool only when the requester's own words call for it.", "Platform / Tools")
reg = load_registry()

assignments: dict[str, list[str]] = {t: [] for t in reg}
for a in agents_with_artifacts():
    d = ui.load_json(Path(a["root_dir"]) / "artifacts" / "agent_definition.json") or {}
    for t in d.get("tools", []):
        assignments.setdefault(t["tool_id"], []).append(a["name"])

cols = st.columns(2, gap="medium")
for i, spec in enumerate(reg.values()):
    net = ui.badge_html("network: " + ", ".join(spec.network_hosts), "warn") if spec.network else ui.badge_html("no network", "ok")
    csvb = ui.badge_html("reads the agent's CSVs only", "neutral") if spec.requires_csv_knowledge else ""
    used = ", ".join(assignments.get(spec.id, [])) or "no agents"
    with cols[i % 2]:
        st.markdown(f"<div class='a-panel'><h4>{html.escape(spec.name)} <span class='a-mono a-muted'>{spec.id}</span></h4>{net} {csvb}"
                    f"<p style='margin:.55rem 0 .3rem;font-size:.9rem'>{html.escape(spec.description)}</p>"
                    f"<div class='a-muted'>When to use: {html.escape(spec.when_to_use)}</div>"
                    f"<div class='a-muted'>Attached to: {html.escape(used)}</div></div>", unsafe_allow_html=True)
        with st.expander(f"Schemas and selection signals · {spec.id}"):
            st.markdown("**Input schema**")
            st.json(spec.input_json_schema(), expanded=False)
            st.markdown("**Output schema**")
            st.json(spec.output_json_schema(), expanded=False)
            st.caption("Selection signals (must appear in the requester's brief, answers or topics): " + ", ".join(spec.selection_signals))

ui.section("Try a tool", "runs the real tool implementation in its sandbox")
tid = st.selectbox("Tool", list(reg), format_func=lambda t: reg[t].name)
ctx = ToolContext(network_hosts=reg[tid].network_hosts)
if tid == "csv_lookup":
    agents = [a for a in agents_with_artifacts() if any(p.suffix == ".csv" for p in (Path(a["root_dir"]) / "documents").glob("*"))]
    if not agents:
        st.caption("No agent has CSV knowledge files to search.")
    else:
        ag = st.selectbox("Search the CSV files of", agents, format_func=lambda a: a["name"])
        docs = {d.filename: d for d in load_folder(Path(ag["root_dir"]) / "documents") if d.kind == "csv" and d.ok}
        ctx = ToolContext(csv_documents=docs, allowed_files=list(docs))
args_default = {"csv_lookup": {"query": "pump", "limit": 5}, "calculator": {"expression": "round(420 * 3 * 1.08, 2)"},
                "weather": {"location": "Rotterdam"}, "current_date": {"timezone": "Asia/Kolkata"}}[tid]
raw = st.text_area("Arguments (JSON)", json.dumps(args_default), height=90)
if st.button("Run tool", type="primary"):
    try:
        out = get_tool(tid).execute(json.loads(raw), ctx)
        st.json(out)
    except json.JSONDecodeError as exc:
        st.error(f"Arguments are not valid JSON: {exc}")
    except ToolError as exc:
        st.error(str(exc))
