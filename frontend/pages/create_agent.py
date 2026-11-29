from __future__ import annotations

import html
import shutil

import pandas as pd
import streamlit as st
from frontend import ui
from frontend.data import Artifacts
from frontend.services import ROOT, factory, health, job_manager

from anchorty.document_processing.loaders import SUPPORTED_EXTENSIONS, load_bytes
from anchorty.intake.interviewer import answers_from_defaults
from anchorty.llm import LLMError
from anchorty.pipeline import STAGE_LABELS, STAGES, BuildOptions, FactoryError
from anchorty.schemas.requirements import GroundingReport, IntakeAnalysis, Requirements

ui.page_header("Create agent", "Describe the assistant you need and give it the documents it may use. Anchorty interviews you, checks "
               "what the documents can actually support, then builds, tests and improves the agent, with every decision on record.",
               "Build / Create agent")

S = st.session_state
S.setdefault("ca_step", 1)
f = factory()
jobs = job_manager()
online = any(h["reachable"] for h in health())


def reset() -> None:
    for k in [k for k in S if k.startswith("ca_")]:
        del S[k]
    S["ca_step"] = 1


def fail(msg: str) -> None:
    ui.callout(msg, "bad", "This step failed")
    if S.get("ca_run"):
        f.store.add_event(S["ca_run"], "error", msg, level="error", agent_id=S.get("ca_ws"))


def demo_sets() -> dict[str, str]:
    out = {}
    for d in sorted((ROOT / "demos").glob("*/documents")):
        if any(d.iterdir()):
            brief = (d.parent / "brief.txt").read_text(encoding="utf-8").strip() if (d.parent / "brief.txt").exists() else ""
            out[d.parent.name] = brief
    return out


labels = ["Brief and documents", "Clarifying questions", "Requirements checkpoint", "Build, test and optimise"]
ui.stepper([(lab, "done" if i + 1 < S["ca_step"] else ("now" if i + 1 == S["ca_step"] else "todo")) for i, lab in enumerate(labels)])

# ------------------------------------------------------------------------------------------- step 1
if S["ca_step"] == 1:
    if not online:
        ui.callout("Building an agent needs a model provider. Add GROQ_API_KEY to .env (or the hosting Secrets panel) or start Ollama, then "
                   "re-check connections on the Overview. Stored demonstration agents remain fully browsable meanwhile.", "warn",
                   "No model provider reachable")
    demos = demo_sets()
    src = st.segmented_control("Knowledge source", ["Upload documents", "Use a bundled demo folder"], default="Upload documents",
                               key="ca_src") or "Upload documents"
    files: list[tuple[str, bytes]] = []
    default_brief = ""
    if src == "Use a bundled demo folder":
        if not demos:
            ui.empty("No demo folders found", "The demos/ directory has no document folders.")
        else:
            name = st.selectbox("Demo folder", list(demos), format_func=lambda n: n.replace("_", " "))
            default_brief = demos.get(name, "")
            for p in sorted((ROOT / "demos" / name / "documents").iterdir()):
                if p.is_file() and not p.name.startswith("."):
                    files.append((p.name, p.read_bytes()))
    else:
        uploads = st.file_uploader("Knowledge documents", type=[e.lstrip(".") for e in SUPPORTED_EXTENSIONS], accept_multiple_files=True,
                                   help="PDF, DOCX, TXT, Markdown and CSV. Unreadable files are reported, never silently dropped.")
        files = [(u.name, u.getvalue()) for u in uploads or []]
    brief = st.text_area("Brief", value=default_brief, height=110, placeholder="I need an assistant that answers HR policy questions for shore staff…",
                         help="One paragraph is enough. Say who will use it and what it must (and must not) do.")

    readable = 0
    if files:
        loaded = [load_bytes(n, b) for n, b in files]
        readable = sum(d.ok for d in loaded)
        ui.section("Document preview", f"{readable} of {len(loaded)} readable")
        ui.table([{"File": d.filename, "Type": d.kind, "Status": ui.badge_html(d.status, "ok" if d.ok else "bad"),
                   "Pages": str(len(d.pages) or "—"), "Rows": str(len(d.rows) or "—"), "Characters": f"{d.char_count:,}",
                   "Problem": d.error or "; ".join(d.warnings)} for d in loaded], numeric=("Pages", "Rows", "Characters"), html_cols=("Status",))
        for d in loaded:
            with st.expander(f"Preview · {d.filename}"):
                if d.kind == "csv" and d.ok:
                    st.dataframe(pd.DataFrame(d.rows[:12]), hide_index=True, use_container_width=True)
                elif d.ok:
                    st.text(d.text[:1500] + ("…" if len(d.text) > 1500 else ""))
                else:
                    st.error(d.error)

    can_start = bool(brief.strip()) and readable > 0 and online
    c1, c2, _ = st.columns([1.3, 1.3, 3])
    interactive = c1.button("Start intake interview", type="primary", disabled=not can_start, use_container_width=True)
    unattended = c2.button("Run unattended", disabled=not can_start, use_container_width=True,
                           help="No questions, default assumptions, auto-approved requirements: the review-day mode.")
    if not (brief.strip() and readable):
        st.caption("Add a brief and at least one readable document to continue.")
    if interactive or unattended:
        ws = f.new_workspace(brief)
        run_id = f.store.start_run("forge", ws.agent_id)
        S.update(ca_ws=ws.agent_id, ca_run=run_id, ca_brief=brief.strip())
        f.ingest_files(ws, files)
        if unattended:
            def unattended_job(ws=ws, run_id=run_id, brief=brief.strip()):  # noqa: ANN001, ANN202
                docs = f.documents(ws)
                analysis = f.phase_intake(ws, brief, docs, run_id)
                req, grounding = f.phase_requirements(ws, brief, docs, analysis, answers_from_defaults(analysis), run_id)
                res = f.phase_build(ws, docs, req, grounding, run_id, BuildOptions())
                f.store.finish_run(run_id, res.status, {"final_score": res.final_score, "readiness": res.readiness})
                return res

            jobs.start_task("build", run_id, ws.agent_id, unattended_job)
            S["ca_step"] = 4
            st.rerun()
        try:
            with st.status("Reading the documents and interviewing the brief…", expanded=False):
                analysis = f.phase_intake(ws, brief.strip(), f.documents(ws), run_id)
            S["ca_analysis"] = analysis.model_dump()
            S["ca_step"] = 2
            st.rerun()
        except (FactoryError, LLMError, ValueError) as exc:
            f.store.finish_run(run_id, "failed", error=str(exc))
            fail(f"Intake failed: {exc}")

# ------------------------------------------------------------------------------------------- step 2
elif S["ca_step"] == 2:
    analysis = IntakeAnalysis.model_validate(S["ca_analysis"])
    ui.kpis([("Understood purpose", "", analysis.understood_purpose), ("Likely audience", "", analysis.audience_guess)])
    if analysis.ambiguities:
        ui.callout("; ".join(analysis.ambiguities), "info", "Open points it noticed")
    provided: dict[str, str] = {}
    with st.form("clarify"):
        if not analysis.questions:
            st.markdown("The brief was clear enough: no clarifying questions were needed.")
        for q in analysis.questions:
            provided[q.id] = st.text_input(q.question, placeholder=f"Default if left blank: {q.default_assumption}", help=q.why_it_matters, key=f"ca_q_{q.id}")
        st.caption(f"{len(analysis.questions)} of at most 5 questions. A blank answer uses the stated default, recorded as an assumption.")
        go = st.form_submit_button("Build requirements", type="primary")
    if go:
        ws = f.workspace(S["ca_ws"])
        try:
            with st.status("Writing requirements and checking what the documents can support…", expanded=False):
                req, grounding = f.phase_requirements(ws, S["ca_brief"], f.documents(ws), analysis, answers_from_defaults(analysis, provided), S["ca_run"])
            S.update(ca_req=req.model_dump(), ca_grounding=grounding.model_dump(), ca_step=3)
            st.rerun()
        except (FactoryError, LLMError, ValueError) as exc:
            fail(f"Requirements step failed: {exc}")
    if st.button("Start over"):
        reset()
        st.rerun()

# ------------------------------------------------------------------------------------------- step 3
elif S["ca_step"] == 3:
    req = Requirements.model_validate(S["ca_req"])
    grounding = GroundingReport.model_validate(S["ca_grounding"])
    ui.callout("Review and edit the requirements. Nothing is generated until you approve.", "info", "Human checkpoint")
    left, right = st.columns([1.1, 1], gap="large")
    with left:
        ui.section("Requirements")
        name = st.text_input("Agent name", req.agent_name)
        purpose = st.text_area("Purpose", req.purpose, height=80)
        audience = st.text_input("Audience", req.audience)
        tone = st.text_input("Tone", req.tone)
        answer_topics = st.text_area("Must answer (one per line)", "\n".join(req.must_answer_topics), height=150)
        refuse_topics = st.text_area("Must refuse (one per line)", "\n".join(req.must_refuse_topics), height=110)
        if req.relevant_tools:
            st.caption("Tools requested: " + ", ".join(t.tool_id for t in req.relevant_tools) + ". The generator's evidence gate makes the final call.")
        if req.assumptions:
            with st.expander(f"Assumptions on record ({len(req.assumptions)})"):
                for a in req.assumptions:
                    st.markdown(f"- {a}")
    with right:
        ui.section("Groundability", f"coverage {ui.pct(grounding.coverage_ratio)}")
        st.markdown(f"<span class='a-muted'>{html.escape(grounding.summary)}</span>", unsafe_allow_html=True)
        for t in grounding.topics:
            tone_ = {"supported": "ok", "partial": "warn", "unsupported": "bad"}[t.status]
            st.markdown(f"{ui.badge_html(t.status, tone_)} <b>{html.escape(t.topic)}</b>", unsafe_allow_html=True)
            for e in t.evidence:
                if e.verified:
                    ui.quote(e.quote, e.source)
            if t.status != "supported" and (t.missing_information or t.downgraded):
                st.caption(t.missing_information or "The auditor's claim could not be verified against the documents.")
        if grounding.recommended_documents:
            st.markdown("**To close the gaps, add:**")
            for r in grounding.recommended_documents:
                st.markdown(f"- {r}")
    ui.section("Build options")
    o1, o2, o3 = st.columns(3)
    tournament = o1.toggle("Prompt tournament", value=f.settings.enable_tournament,
                           help="Generate alternative prompts and let a subset of the test set pick the winner. Costs about a third more tokens.")
    redteam = o2.toggle("Undertow red-team", value=f.settings.enable_redteam, help="Attack the finished agent where the knowledge map found weak spots.")
    ablation = o3.toggle("Undertow ablation", value=False, help="One extra evaluation pass without Undertow's hardening, to measure its effect.")

    def edited() -> Requirements:
        new = req.model_copy(deep=True)
        new.agent_name, new.purpose, new.audience, new.tone = name.strip() or req.agent_name, purpose.strip(), audience.strip(), tone.strip()
        new.must_answer_topics = [x.strip() for x in answer_topics.splitlines() if x.strip()]
        new.must_refuse_topics = [x.strip() for x in refuse_topics.splitlines() if x.strip()]
        edits = []
        for label, before, after in (("must-answer", req.must_answer_topics, new.must_answer_topics), ("must-refuse", req.must_refuse_topics, new.must_refuse_topics)):
            edits += [f"added {label} topic: {t}" for t in after if t not in before] + [f"removed {label} topic: {t}" for t in before if t not in after]
        for label, a, b in (("name", req.agent_name, new.agent_name), ("purpose", req.purpose, new.purpose), ("audience", req.audience, new.audience), ("tone", req.tone, new.tone)):
            if a != b:
                edits.append(f"changed {label}")
        new.human_edits = edits
        return new

    b1, b2, b3, _ = st.columns([1.4, 1.4, 1, 2])
    if b1.button("Approve and build", type="primary", use_container_width=True):
        new = edited()
        if not new.must_answer_topics:
            ui.callout("At least one must-answer topic is required.", "bad")
        else:
            new.approved_by_human = True
            ws = f.workspace(S["ca_ws"])
            if new.must_answer_topics != req.must_answer_topics:
                with st.status("Topics changed: re-checking groundability…"):
                    grounding = f.assess_grounding(ws, f.documents(ws), new, S["ca_run"])
            f.store.add_event(S["ca_run"], "requirements", f"Requirements approved by requester ({len(new.human_edits)} edit(s))", data={"edits": new.human_edits}, agent_id=ws.agent_id)
            jobs.start_build(f, ws, new, grounding, S["ca_run"], BuildOptions(tournament=tournament, redteam=redteam, ablation=ablation))
            S["ca_step"] = 4
            st.rerun()
    if b2.button("Re-check groundability", use_container_width=True):
        new = edited()
        ws = f.workspace(S["ca_ws"])
        try:
            with st.status("Checking the edited topics against the documents…"):
                g = f.assess_grounding(ws, f.documents(ws), new, S["ca_run"])
            S.update(ca_req=new.model_dump(), ca_grounding=g.model_dump())
            st.rerun()
        except LLMError as exc:
            fail(f"Groundability check failed: {exc}")
    if b3.button("Discard", use_container_width=True):
        agent = f.store.get_agent(S["ca_ws"])
        if agent:
            f.store.finish_run(S["ca_run"], "cancelled")
            f.store.delete_agent(S["ca_ws"])
            shutil.rmtree(agent["root_dir"], ignore_errors=True)
        reset()
        st.rerun()

# ------------------------------------------------------------------------------------------- step 4
elif S["ca_step"] == 4:
    run_id, agent_id = S["ca_run"], S["ca_ws"]

    def stage_view() -> bool:
        run = f.store.get_run(run_id) or {}
        events = f.store.list_events(run_id=run_id, limit=2000)
        seen = {e["stage"] for e in events if e["level"] == "stage"}
        current, status = run.get("stage", ""), run.get("status", "running")
        steps = []
        for s in STAGES:
            if s == current:
                state = "err" if status == "failed" else ("now" if status == "running" else "done")
            else:
                state = "done" if s in seen else "todo"
            steps.append((STAGE_LABELS[s], state))
        ui.stepper(steps)
        prog = [e for e in events if e["level"] == "progress"]
        if status == "running":
            last = prog[-1]["message"] if prog else "working…"
            st.markdown(f"{ui.badge_html('running', 'info')} <b>{STAGE_LABELS.get(current, current or 'Starting')}</b> "
                        f"<span class='a-muted'>· {html.escape(last)}</span>", unsafe_allow_html=True)
        notable = [e for e in events if e["level"] not in ("progress", "stage")][-8:]
        for e in reversed(notable):
            tone = {"error": "bad", "warning": "warn", "success": "ok"}.get(e["level"], "neutral")
            st.markdown(f"<div style='margin:.15rem 0'>{ui.dot_html(tone)}<span class='a-mono a-muted'>{e['stage']}</span> "
                        f"<span style='font-size:.88rem'>{html.escape(e['message'][:220])}</span></div>", unsafe_allow_html=True)
        job = jobs.get(run_id)
        return status != "running" or (job is not None and not job.alive)

    run = f.store.get_run(run_id) or {}
    if run.get("status", "running") == "running" and (jobs.get(run_id) is None or jobs.get(run_id).alive):
        ui.callout("The factory is working. You can leave this page: the run continues in the background and appears in the Agent library.", "info")

        @st.fragment(run_every="2s")
        def live() -> None:
            if stage_view():
                st.rerun(scope="app")

        live()
    else:
        stage_view()
        agent = f.store.get_agent(agent_id) or {}
        A = Artifacts(agent) if agent else None
        halt = A.halt if A else None
        S["selected_agent"] = agent_id
        if halt:
            ui.callout(f"{halt['summary']} {halt['retry_hint']}", "warn", f"Stopped during {halt['stage'].replace('_', ' ')}")
        elif run.get("status") in ("succeeded", "stopped_budget", "stopped_quota"):
            sc = A.scorecard if A else {}
            ui.callout(f"Final score {ui.score(agent.get('final_score'))} · readiness {(agent.get('readiness') or '').replace('_', ' ')} · "
                       f"{sc.get('eval_cases', '?')} generated test cases.", "ok", f"{agent.get('name')} is built")
            if run.get("status") in ("stopped_budget", "stopped_quota"):
                ui.callout("The models ran out before every stage finished; the report lists what was skipped and why.", "warn")
            c1, c2, c3 = st.columns(3)
            if c1.button("Chat with the agent", type="primary", use_container_width=True):
                st.switch_page("frontend/pages/runtime.py")
            if c2.button("Quality report", use_container_width=True):
                st.switch_page("frontend/pages/reports.py")
            if c3.button("Undertow analysis", use_container_width=True):
                st.switch_page("frontend/pages/undertow.py")
        else:
            job = jobs.get(run_id)
            ui.callout(str(run.get("error") or (job.error if job else "unknown error")), "bad", "The run did not complete")
            if A and A.exists("eval_generation_failure.json"):
                st.caption("The evaluation generator could not verify enough test cases; its report is in the agent's artifacts.")
        if st.button("Create another agent", icon=":material/add:"):
            reset()
            st.rerun()
