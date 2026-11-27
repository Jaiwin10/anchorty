from __future__ import annotations

import json
from pathlib import Path

import streamlit as st
from frontend import ui
from frontend.services import agents_with_artifacts

from anchorty.document_processing.loaders import load_folder
from anchorty.tools import ToolContext, ToolError, get_tool, load_registry

ui.header("Tool Registry", "The only actions a generated agent can take. Each tool has validated input/output schemas and permissions; the "
          "generator attaches a tool only when the requester's own words call for it.", "Platform")
reg = load_registry()

assignments: dict[str, list[str]] = {t: [] for t in reg}
for a in agents_with_artifacts():
    d = ui.load_json(Path(a["root_dir"]) / "artifacts" / "agent_definition.json") or {}
    for t in d.get("tools", []):
        assignments.setdefault(t["tool_id"], []).append(a["name"])

for spec in reg.values():
    net = ui.chip_html("network: " + ", ".join(spec.network_hosts), "warn") if spec.network else ui.chip_html("no network", "ok")
    csvb = ui.chip_html("reads agent CSVs only", "neutral") if spec.requires_csv_knowledge else ""
    st.markdown(f"<div class='anc-card'><h4>{spec.name} <span class='anc-mono anc-muted'>{spec.id}</span></h4>{net} {csvb}"
                f"<p style='margin:.5rem 0 .2rem'>{spec.description}</p><span class='anc-muted'>When to use: {spec.when_to_use}</span><br/>"
                f"<span class='anc-muted'>Attached to: {', '.join(assignments.get(spec.id, [])) or 'no agents'}</span></div>", unsafe_allow_html=True)
    with st.expander(f"Schemas and selection signals — {spec.id}"):
        a, b = st.columns(2)
        a.markdown("**Input schema**")
        a.json(spec.input_json_schema(), expanded=False)
        b.markdown("**Output schema**")
        b.json(spec.output_json_schema(), expanded=False)
        st.caption("Selection signals (must appear in the requester's brief, answers or topics): " + ", ".join(spec.selection_signals))

ui.rule()
st.subheader("Try a tool")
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
