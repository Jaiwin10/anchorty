from __future__ import annotations

import difflib
import json
import shutil
from pathlib import Path

import pandas as pd
import streamlit as st
from frontend import ui

from anchorty.persistence import get_store
from anchorty.pipeline.library import export_bundle_zip
from anchorty.schemas.agent import AgentDefinition

ui.header("Agent Library", "Every agent the factory has produced, with its definition history, knowledge base and audit trail.", "Factory")
store = get_store()
agents = store.list_agents()
if not agents:
    ui.empty("No agents yet", "Agents appear here as soon as you start building one in Create Agent.")
    st.stop()

flt = st.segmented_control("Show", ["All", "Ready", "Needs attention", "In progress"], default="All")


def keep(a: dict) -> bool:
    if flt == "Ready":
        return a["readiness"] == "ready"
    if flt == "Needs attention":
        return a["status"] in ("failed", "interrupted") or a["readiness"] in ("not_ready", "ready_with_caveats")
    if flt == "In progress":
        return a["status"] in ("drafting", "requirements", "building")
    return True


shown = [a for a in agents if keep(a)]
st.dataframe(
    pd.DataFrame([{"Agent": a["name"], "ID": a["id"], "Status": a["status"], "Version": a["current_version"], "Score": a["final_score"],
                   "Readiness": (a["readiness"] or "").replace("_", " "), "Origin": a["origin"], "Created": a["created_at"][:16].replace("T", " ")} for a in shown]),
    hide_index=True, use_container_width=True,
    column_config={"Score": st.column_config.ProgressColumn("Score", min_value=0, max_value=1, format="%.2f")},
)
if not shown:
    st.stop()

ids = [a["id"] for a in shown]
pre = st.session_state.get("selected_agent")
sel = st.selectbox("Open agent", ids, index=ids.index(pre) if pre in ids else 0, format_func=lambda i: next(f"{a['name']} · {i}" for a in shown if a["id"] == i))
st.session_state["selected_agent"] = sel
agent = next(a for a in shown if a["id"] == sel)
root = Path(agent["root_dir"])
art = root / "artifacts"

st.markdown(f"### {agent['name']} {ui.status_html(agent['status'])} {ui.readiness_html(agent['readiness'])}", unsafe_allow_html=True)
st.caption(agent["brief"])
c1, c2, c3, c4, c5 = st.columns(5)
has_def = (art / "agent_definition.json").exists()
if c1.button("Open in runtime", type="primary", disabled=not has_def):
    st.switch_page("frontend/pages/runtime.py")
if c2.button("Evaluations", disabled=not (art / "eval_set.json").exists()):
    st.switch_page("frontend/pages/evaluations.py")
if c3.button("Optimisation history", disabled=not (art / "iteration_log.json").exists()):
    st.switch_page("frontend/pages/optimization.py")
if root.exists():
    c4.download_button("Export bundle (.zip)", export_bundle_zip(root), file_name=f"{agent['id']}.zip", mime="application/zip")


@st.dialog("Delete agent")
def confirm_delete(a: dict) -> None:
    st.write(f"Permanently delete **{a['name']}** (`{a['id']}`), its documents, index, versions and reports?")
    typed = st.text_input("Type the agent id to confirm")
    if st.button("Delete permanently", type="primary", disabled=typed.strip() != a["id"]):
        store.delete_agent(a["id"])
        shutil.rmtree(a["root_dir"], ignore_errors=True)
        st.session_state.pop("selected_agent", None)
        st.rerun()


if c5.button("Delete…"):
    confirm_delete(agent)

tabs = st.tabs(["Definition", "Versions", "Knowledge", "Requirements", "Audit trail"])
with tabs[0]:
    if not has_def:
        ui.empty("No definition yet", "The definition is written when the factory reaches agent generation.")
    else:
        d = AgentDefinition.model_validate(ui.load_json(art / "agent_definition.json"))
        k = d.knowledge
        cols = st.columns(4)
        with cols[0]:
            ui.tile("Version", f"v{d.version}", d.meta.change_summary[:60])
        with cols[1]:
            ui.tile("Retrieval", f"{k.retrieval.mode} · k={k.retrieval.top_k}", f"min score {k.retrieval.min_score}")
        with cols[2]:
            ui.tile("Chunking", f"{k.chunking.chunk_size} chars", f"overlap {k.chunking.chunk_overlap}")
        with cols[3]:
            ui.tile("Tools", str(len(d.tools)), ", ".join(t.tool_id for t in d.tools) or "none attached")
        st.write("")
        for s in d.ordered_sections():
            with st.expander(s.title):
                st.markdown(s.text)
        with st.expander("Refusal policy"):
            st.json(d.refusal_policy.model_dump())
        with st.expander("Raw agent_definition.json"):
            st.json(d.model_dump(mode="json"), expanded=False)
        gen = ui.load_json(art / "generation_report.json") or {}
        if gen.get("tool_decisions"):
            st.markdown("**Tool selection decisions**")
            st.dataframe(pd.DataFrame(gen["tool_decisions"]), hide_index=True, use_container_width=True)
with tabs[1]:
    versions = store.list_versions(sel)
    if not versions:
        ui.empty("No versions recorded", "Versions are recorded after the first evaluation.")
    else:
        st.dataframe(pd.DataFrame([{"Version": v["version"], "Score": v["score"], "Change": v["change_summary"], "Recorded": v["created_at"][:16]} for v in versions]),
                     hide_index=True, use_container_width=True)
        files = {int(p.stem.split(".v")[1]): p for p in (art / "definitions").glob("agent_definition.v*.json") if p.stem.split(".v")[1].isdigit()}
        if len(files) >= 2:
            a_v, b_v = st.columns(2)
            va = a_v.selectbox("Compare version", sorted(files), index=0)
            vb = b_v.selectbox("with version", sorted(files), index=len(files) - 1)
            da = AgentDefinition.model_validate(ui.load_json(files[va]))
            db = AgentDefinition.model_validate(ui.load_json(files[vb]))
            ja = json.dumps(da.model_dump(mode="json", exclude={"meta"}), indent=1).splitlines()
            jb = json.dumps(db.model_dump(mode="json", exclude={"meta"}), indent=1).splitlines()
            diff = "\n".join(difflib.unified_diff(ja, jb, f"v{va}", f"v{vb}", lineterm="", n=1))
            st.code(diff or "No differences.", language="diff")
with tabs[2]:
    manifest = ui.load_json(art / "documents_manifest.json") or []
    if manifest:
        st.dataframe(pd.DataFrame(manifest)[["filename", "kind", "status", "chars", "pages", "rows", "error"]], hide_index=True, use_container_width=True)
    kbs = store.list_kb_versions(sel)
    for kb in kbs:
        st.markdown(f"**Knowledge base v{kb['version']}** · {kb['created_at'][:16]} · " + ", ".join(d["filename"] for d in kb["manifest"].get("documents", [])))
    idx_dirs = [p for p in (root / "index").glob("*") if (p / "manifest.json").exists()]
    st.caption(f"{len(idx_dirs)} index build(s) on disk (one per chunking/embedding configuration).")
with tabs[3]:
    req = ui.load_json(art / "requirements.json")
    if req:
        st.json(req, expanded=False)
    g = ui.load_json(art / "grounding_report.json")
    if g:
        st.markdown(f"**Groundability:** {g['summary']}")
with tabs[4]:
    ev = store.list_events(agent_id=sel, limit=400)
    ev = [e for e in ev if e["level"] != "progress"]
    if ev:
        st.dataframe(pd.DataFrame([{"Time": e["ts"][:19].replace("T", " "), "Stage": e["stage"], "Level": e["level"], "Event": e["message"]} for e in ev][::-1]),
                     hide_index=True, use_container_width=True, height=420)
    runs = store.list_runs(agent_id=sel)
    if runs:
        st.markdown("**Runs**")
        st.dataframe(pd.DataFrame([{"Run": r["id"], "Kind": r["kind"], "Status": r["status"], "Stage": r["stage"], "Started": r["started_at"][:16],
                                    "Finished": (r["finished_at"] or "")[:16], "Error": r["error"]} for r in runs]), hide_index=True, use_container_width=True)
