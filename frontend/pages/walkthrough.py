"""Guided walkthrough: one agent's real run, stage by stage, in the order a reviewer needs to understand it.

Everything shown is read from that agent's committed artifacts; each step links to the page with the full detail.
"""

from __future__ import annotations

import html

import streamlit as st
from frontend import ui
from frontend.data import Artifacts
from frontend.services import agent_picker

ui.page_header(
    "Guided walkthrough",
    "Follow one agent from brief to readiness verdict. Every figure below comes from that agent's recorded run; each step opens the page "
    "with the full evidence.",
    "Workspace / Walkthrough",
)
agent = agent_picker()
if agent is None:
    ui.empty("No agents to walk through", "Build an agent in Create agent, or restart the app to re-import the two demonstration agents.")
    st.stop()

A = Artifacts(agent)
sc = A.scorecard
ui.agent_banner(agent, sc)
if agent.get("origin") == "demo":
    ui.callout("You are viewing a stored demonstration run: the unedited artifacts of an unattended build, committed to the repository. "
               "Nothing on this page calls a model. New builds from Create agent appear alongside it as live runs.", "info")


def step(n: int, title: str, page: str | None = None, label: str = "") -> None:
    c1, c2 = st.columns([4, 1.25])
    c1.markdown(f"<div class='a-section' style='margin-top:1.3rem'><h3><span class='a-mono' style='color:#B7802A'>{n:02d}</span>"
                f"&nbsp;&nbsp;{html.escape(title)}</h3></div>", unsafe_allow_html=True)
    if page:
        with c2:
            st.write("")
            st.page_link(page, label=label or "Open", icon=":material/arrow_forward:")


# 1 ------------------------------------------------------------------------------------------------ request
step(1, "The request: one paragraph and a folder of documents", "frontend/pages/library.py", "Agent library")
a, b = st.columns([1.2, 1], gap="large")
with a:
    st.markdown("**Brief, exactly as submitted**")
    ui.quote(agent.get("brief") or "(no brief recorded)")
with b:
    docs = A.documents
    if docs:
        ui.table([{"Document": d["filename"], "Type": d["kind"], "Extracted": f'{d["chars"]:,} chars' if d.get("chars") else "—",
                   "Status": ui.badge_html(d["status"], "ok" if d["status"] == "ok" else "bad")} for d in docs], html_cols=("Status",))

# 2 ------------------------------------------------------------------------------------------------ intake
step(2, "Intake interview and requirements", "frontend/pages/library.py", "Requirements")
intake = A.json("intake_analysis.json") or {}
req = A.requirements or {}
a, b = st.columns([1.2, 1], gap="large")
with a:
    qs = intake.get("questions", [])
    st.markdown(f"**{len(qs)} clarifying question(s)** <span class='a-muted'>· at most 5 allowed · unanswered ones fall back to a recorded "
                "assumption</span>", unsafe_allow_html=True)
    for q in qs:
        st.markdown(f"<div style='margin:.35rem 0;font-size:.9rem'>{html.escape(q['question'])}<br/><span class='a-muted'>default: "
                    f"{html.escape(q.get('default_assumption', ''))}</span></div>", unsafe_allow_html=True)
    if not qs:
        st.markdown("<span class='a-muted'>The brief was specific enough that no questions were needed.</span>", unsafe_allow_html=True)
with b:
    ui.kpis([("Must answer", str(len(req.get("must_answer_topics", []))), "topics"),
             ("Must refuse", str(len(req.get("must_refuse_topics", []))), "topics"),
             ("Human checkpoint", "approved" if req.get("approved_by_human") else "unattended", "requester review")])
    if req.get("must_refuse_topics"):
        st.markdown("<span class='a-muted'>Refuses: " + html.escape(", ".join(req["must_refuse_topics"][:6])) + "</span>", unsafe_allow_html=True)

# 3 ------------------------------------------------------------------------------------------------ groundability
step(3, "Groundability guard: what the documents can actually support")
g = A.grounding or {}
if g:
    counts = {s: sum(t["status"] == s for t in g["topics"]) for s in ("supported", "partial", "unsupported")}
    ui.kpis([("Supported", str(counts["supported"]), "verbatim evidence verified", "ok"), ("Partial", str(counts["partial"]), "some detail missing", "warn"),
             ("Unsupported", str(counts["unsupported"]), "become refusal boundaries", "bad" if counts["unsupported"] else ""),
             ("Downgraded", str(sum(t.get("downgraded", False) for t in g["topics"])), "LLM claims that failed quote checks")])
    gaps = [t for t in g["topics"] if t["status"] == "unsupported"]
    if gaps:
        st.markdown("**Gaps flagged before any agent was generated:** " + ", ".join(html.escape(t["topic"]) for t in gaps), unsafe_allow_html=True)

# 4 ------------------------------------------------------------------------------------------------ generation
step(4, "Agent generation and tool selection", "frontend/pages/library.py", "Agent definition")
d = A.definition or {}
gen = A.generation_report
if d:
    r = d["knowledge"]["retrieval"]
    a, b = st.columns([1, 1.2], gap="large")
    with a:
        ui.kpis([("Prompt sections", str(len(d.get("prompt_sections", []))), "declarative, no code"),
                 ("Retrieval", f'{r["mode"]} · top {r["top_k"]}', f'chunks of {d["knowledge"]["chunking"]["chunk_size"]} chars'),
                 ("Tools attached", str(len(d.get("tools", []))), ", ".join(t["tool_id"] for t in d.get("tools", [])) or "none")])
    with b:
        if gen.get("tool_decisions"):
            ui.table([{"Tool": t["tool_id"], "Decision": ui.badge_html("attached" if t["attached"] else "not attached", "ok" if t["attached"] else "neutral"),
                       "Why": t["reason"][:90]} for t in gen["tool_decisions"]], html_cols=("Decision",))

# 5 ------------------------------------------------------------------------------------------------ evaluation
step(5, "A test set written from the documents, then frozen", "frontend/pages/evaluations.py", "Evaluations")
es = A.eval_set
if es and sc:
    cats = sc.get("cases_by_category", {})
    ui.kpis([("Test cases", str(len(es.cases)), f"hash {es.frozen_hash[:8]}"),
             ("Rejected in verification", str(es.generation_report.get("rejected", 0)), "never silently replaced"),
             *[(k.replace("_", " "), str(v), "cases") for k, v in cats.items()]])

# 6 ------------------------------------------------------------------------------------------------ optimisation
step(6, "Judge, diagnose, repair: the optimisation loop", "frontend/pages/optimization.py", "Optimization")
log = A.iteration_log
if log:
    delta = log["final_score"] - log["initial_score"]
    ui.kpis([("Initial score", ui.score(log["initial_score"], 3)), ("Final score", ui.score(log["final_score"], 3), f"{delta:+.3f}",
             ui.score_tone(log["final_score"])), ("Iterations", f"{len(log['iterations'])} of max {log['max_iterations']}"),
             ("Kept version", f"v{log['best_version']}", "only if the frozen score did not drop")])
    st.markdown(f"<span class='a-muted'>Stop reason: {html.escape(log['stop_reason'])}</span>", unsafe_allow_html=True)

# 7 ------------------------------------------------------------------------------------------------ undertow
step(7, "Undertow: risks found before testing", "frontend/pages/undertow.py", "Undertow")
kg = A.graph
if kg:
    conf = kg.confirmed_conflicts()
    rt = A.redteam or {}
    ui.kpis([("Verified claims", str(kg.stats.get("claims", 0))), ("Confirmed conflicts", str(len(conf)), f"of {kg.stats.get('conflict_candidates', 0)} candidates",
             "bad" if conf else ""), ("Look-alike passages", str(kg.stats.get("distractor_pairs", 0))),
             ("Red-team break rate", ui.pct(rt.get("break_rate")), f"{len(rt.get('probes', []))} attacks" if rt else "not run",
              "bad" if rt.get("break_rate") else "ok" if rt else "")])
    for c in conf[:2]:
        vals = " vs ".join(f"{cl.value} ({cl.source})" for cl in c.claims)
        st.markdown(f"{ui.badge_html(c.verdict, 'bad')} <b>{html.escape(c.subject)}</b> · {html.escape(vals)}", unsafe_allow_html=True)

# 8 ------------------------------------------------------------------------------------------------ verdict
step(8, "The verdict: an honest quality report", "frontend/pages/reports.py", "Quality report")
rd = sc.get("readiness", {})
if rd:
    tone = ui.READINESS_TONE.get(rd.get("status"), "neutral")
    reasons = [*(f"Blocking: {x}" for x in rd.get("blocking_reasons", [])), *(f"Caveat: {x}" for x in rd.get("caveats", []))]
    ui.callout(" · ".join(reasons) or "No blocking reasons or caveats.", tone, f"Readiness: {rd.get('status', '').replace('_', ' ')}")
final_run = A.runs.get(max(A.runs)) if A.runs else None
fails = [r for r in final_run.results if not r.passed] if final_run else []
if fails:
    ui.table([{"Case": r.case_id, "Type": r.subtype.replace("_", " "), "Failure": (r.failure_category or "").replace("_", " "),
               "Why": (r.failure_reasons[0] if r.failure_reasons else "")[:110]} for r in fails[:6]])

# 9 ------------------------------------------------------------------------------------------------ runtime
step(9, "Talk to the agent it built", "frontend/pages/runtime.py", "Agent runtime")
st.markdown("<span class='a-muted'>The generic runtime loads any definition with only its own documents and tools, cites every fact, and "
            "declines what the documents do not cover. It needs a configured model provider.</span>", unsafe_allow_html=True)
