from __future__ import annotations

import difflib
import html
import json
import shutil

import pandas as pd
import streamlit as st
from frontend import ui
from frontend.data import Artifacts
from frontend.services import agent_label

from anchorty.config import get_settings
from anchorty.persistence import get_store
from anchorty.pipeline.library import BundleError, export_bundle_zip, import_bundle_zip
from anchorty.schemas.agent import AgentDefinition

ui.page_header("Agent library", "Every agent the factory has produced or imported: its definition and version history, knowledge base, "
               "requirements and complete audit trail. Bundles export and import as a single zip.", "Build / Library")
store = get_store()


@st.dialog("Import an agent bundle")
def import_dialog() -> None:
    st.markdown("Upload a zip exported from Anchorty (it holds `documents/` and `artifacts/`). The agent appears in the library with its "
                "scores and full history.")
    up = st.file_uploader("Bundle (.zip)", type=["zip"], key="lib_import")
    if st.button("Import", type="primary", disabled=up is None):
        try:
            new_id = import_bundle_zip(up.getvalue(), get_settings(), store)
            st.session_state["selected_agent"] = new_id
            st.session_state["lib_notice"] = f"Imported {new_id}."
            st.rerun()
        except (BundleError, ValueError) as exc:
            st.error(f"Import failed: {exc}")


agents = store.list_agents()
top_l, top_r = st.columns([4, 1])
flt = top_l.segmented_control("Show", ["All", "Ready", "Needs attention", "In progress"], default="All", key="lib_filter") or "All"
if top_r.button("Import bundle", icon=":material/upload:", use_container_width=True):
    import_dialog()
if notice := st.session_state.pop("lib_notice", None):
    st.success(notice)
if not agents:
    ui.empty("No agents yet", "Agents appear here as soon as you start building one in Create agent, or when you import a bundle.")
    st.stop()


def keep(a: dict) -> bool:
    if flt == "Ready":
        return a["readiness"] == "ready"
    if flt == "Needs attention":
        return a["status"] in ("failed", "interrupted", "stopped_quota", "stopped_budget") or a["readiness"] in ("not_ready", "ready_with_caveats")
    if flt == "In progress":
        return a["status"] in ("drafting", "requirements", "building")
    return True


shown = [a for a in agents if keep(a)]
if not shown:
    ui.empty("No agents match this filter", "Choose All to see every agent.")
    st.stop()
ui.table([{"Agent": f"<b>{html.escape(a['name'])}</b><br/><span class='a-mono a-muted'>{html.escape(a['id'])}</span>",
           "Source": {"demo": "demo run", "imported": "imported"}.get(a["origin"], "live build"), "Status": ui.status_html(a["status"]),
           "Readiness": ui.readiness_html(a["readiness"]), "Score": ui.bar_html(a["final_score"]), "Version": f"v{a['current_version'] or 0}",
           "Created": a["created_at"][:10]} for a in shown], html_cols=("Agent", "Status", "Readiness", "Score"))

ids = [a["id"] for a in shown]
pre = st.session_state.get("selected_agent")
by_id = {a["id"]: a for a in shown}
sel = st.selectbox("Open agent", ids, index=ids.index(pre) if pre in ids else 0, format_func=lambda i: agent_label(by_id[i]), key="lib_open")
st.session_state["selected_agent"] = sel
agent = by_id[sel]
A = Artifacts(agent)
ui.agent_banner(agent, A.scorecard)
if agent.get("brief"):
    ui.quote(agent["brief"], "brief")

has_def = A.exists("agent_definition.json")
c1, c2, c3, c4, c5 = st.columns(5)
if c1.button("Chat with agent", type="primary", disabled=not has_def, use_container_width=True):
    st.switch_page("frontend/pages/runtime.py")
if c2.button("Evaluations", disabled=not A.exists("eval_set.json"), use_container_width=True):
    st.switch_page("frontend/pages/evaluations.py")
if c3.button("Quality report", disabled=not A.exists("quality_report.md"), use_container_width=True):
    st.switch_page("frontend/pages/reports.py")
if A.root.exists():
    c4.download_button("Export bundle", export_bundle_zip(A.root), file_name=f"{agent['id']}.zip", mime="application/zip",
                       icon=":material/download:", use_container_width=True)


@st.dialog("Delete agent")
def confirm_delete(a: dict) -> None:
    st.write(f"Permanently delete **{a['name']}** (`{a['id']}`) with its documents, index, versions and reports?")
    typed = st.text_input("Type the agent id to confirm")
    if st.button("Delete permanently", type="primary", disabled=typed.strip() != a["id"]):
        store.delete_agent(a["id"])
        shutil.rmtree(a["root_dir"], ignore_errors=True)
        st.session_state.pop("selected_agent", None)
        st.rerun()


if c5.button("Delete…", use_container_width=True, icon=":material/delete:"):
    confirm_delete(agent)

tabs = st.tabs(["Definition", "Versions", "Knowledge", "Requirements", "Audit trail"])
with tabs[0]:
    if not has_def:
        ui.empty("No definition yet", "The definition is written when the factory reaches agent generation.")
    else:
        d = AgentDefinition.model_validate(A.definition)
        k = d.knowledge
        ui.kpis([("Version", f"v{d.version}", d.meta.change_summary[:70]),
                 ("Retrieval", f"{k.retrieval.mode} · top {k.retrieval.top_k}", f"min score {k.retrieval.min_score}"),
                 ("Chunking", f"{k.chunking.chunk_size} chars", f"overlap {k.chunking.chunk_overlap}"),
                 ("Tools", str(len(d.tools)), ", ".join(t.tool_id for t in d.tools) or "none attached")])
        a, b = st.columns([1.3, 1], gap="large")
        with a:
            ui.section("System prompt sections")
            for s in d.ordered_sections():
                with st.expander(s.title):
                    st.markdown(s.text)
            with st.expander("Raw agent_definition.json"):
                st.json(d.model_dump(mode="json"), expanded=False)
        with b:
            ui.section("Tool selection", "the evidence gate's decision for every registry tool")
            gen = A.generation_report
            if gen.get("tool_decisions"):
                ui.table([{"Tool": t["tool_id"], "Decision": ui.badge_html("attached" if t["attached"] else "not attached",
                                                                          "ok" if t["attached"] else "neutral"), "Reason": t["reason"][:120]}
                          for t in gen["tool_decisions"]], html_cols=("Decision",))
            ui.section("Refusal policy")
            rp = d.refusal_policy
            st.markdown(f"<span class='a-muted'>Must refuse:</span> {html.escape(', '.join(rp.must_refuse_topics) or '—')}<br/>"
                        f"<span class='a-muted'>Not covered by the documents:</span> {html.escape(', '.join(rp.unsupported_topics[:6]) or '—')}",
                        unsafe_allow_html=True)
with tabs[1]:
    versions = store.list_versions(sel)
    if not versions:
        ui.empty("No versions recorded", "Versions are recorded after the first evaluation.")
    else:
        ui.table([{"Version": f"v{v['version']}", "Score": ui.bar_html(v["score"]), "Change": v["change_summary"][:140],
                   "Recorded": v["created_at"][:16].replace("T", " ")} for v in versions], html_cols=("Score",))
        files = {int(p.stem.split(".v")[1]): p for p in (A.art / "definitions").glob("agent_definition.v*.json") if p.stem.split(".v")[1].isdigit()}
        if len(files) >= 2:
            ui.section("Compare versions")
            a_v, b_v = st.columns(2)
            va = a_v.selectbox("From", sorted(files), index=0, format_func=lambda v: f"v{v}")
            vb = b_v.selectbox("To", sorted(files), index=len(files) - 1, format_func=lambda v: f"v{v}")
            ja = json.dumps(AgentDefinition.model_validate(ui.load_json(files[va])).model_dump(mode="json", exclude={"meta"}), indent=1).splitlines()
            jb = json.dumps(AgentDefinition.model_validate(ui.load_json(files[vb])).model_dump(mode="json", exclude={"meta"}), indent=1).splitlines()
            st.code("\n".join(difflib.unified_diff(ja, jb, f"v{va}", f"v{vb}", lineterm="", n=1)) or "No differences.", language="diff")
with tabs[2]:
    docs = A.documents
    if docs:
        ui.table([{"File": d["filename"], "Type": d["kind"], "Status": ui.badge_html(d["status"], "ok" if d["status"] == "ok" else "bad"),
                   "Characters": f'{d.get("chars", 0):,}', "Pages": str(d.get("pages") or "—"), "Rows": str(d.get("rows") or "—"),
                   "Problem": d.get("error") or ""} for d in docs], numeric=("Characters", "Pages", "Rows"), html_cols=("Status",))
    else:
        ui.empty("No documents recorded", "The document manifest is written when documents are ingested.")
    for kb in store.list_kb_versions(sel):
        st.markdown(f"<span class='a-muted'>Knowledge base v{kb['version']} · {kb['created_at'][:16].replace('T', ' ')} · "
                    + html.escape(", ".join(d["filename"] for d in kb["manifest"].get("documents", []))) + "</span>", unsafe_allow_html=True)
with tabs[3]:
    req, g = A.requirements, A.grounding
    if not req:
        ui.empty("No requirements yet", "Requirements are written after the intake interview.")
    else:
        a, b = st.columns(2, gap="large")
        with a:
            ui.section("Requirements")
            ui.table([{"Field": k.replace("_", " "), "Value": v if isinstance(v, str) else ", ".join(map(str, v))}
                      for k, v in req.items() if k in ("purpose", "scope", "audience", "tone", "must_answer_topics", "must_refuse_topics") and v])
            if req.get("assumptions"):
                with st.expander(f"Assumptions on record ({len(req['assumptions'])})"):
                    for x in req["assumptions"]:
                        st.markdown(f"- {x}")
        with b:
            ui.section("Groundability", f"coverage {ui.pct(g.get('coverage_ratio'))}" if g else "")
            if g:
                tone = {"supported": "ok", "partial": "warn", "unsupported": "bad"}
                ui.table([{"Topic": t["topic"], "Status": ui.badge_html(t["status"], tone.get(t["status"], "neutral"))} for t in g["topics"]],
                         html_cols=("Status",))
with tabs[4]:
    ev = [e for e in store.list_events(agent_id=sel, limit=400) if e["level"] != "progress"]
    if ev:
        st.dataframe(pd.DataFrame([{"Time": e["ts"][:19].replace("T", " "), "Stage": e["stage"], "Level": e["level"], "Event": e["message"]}
                                   for e in ev][::-1]), hide_index=True, use_container_width=True, height=380)
    else:
        st.markdown("<span class='a-muted'>No audit events recorded for this agent (imported agents bring their artifacts, not their log).</span>",
                    unsafe_allow_html=True)
    runs = store.list_runs(agent_id=sel)
    if runs:
        ui.section("Runs")
        ui.table([{"Run": r["id"], "Kind": r["kind"], "Status": ui.status_html(r["status"]), "Stage": r["stage"] or "",
                   "Started": r["started_at"][:16].replace("T", " "), "Error": (r["error"] or "")[:90]} for r in runs[:12]], html_cols=("Status",))
