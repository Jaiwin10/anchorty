from __future__ import annotations

import shutil

import pandas as pd
import streamlit as st
from frontend import ui
from frontend.services import ROOT, factory, job_manager

from anchorty.document_processing.loaders import SUPPORTED_EXTENSIONS, load_bytes
from anchorty.intake.interviewer import answers_from_defaults
from anchorty.llm import LLMError
from anchorty.pipeline import STAGE_LABELS, STAGES, BuildOptions, FactoryError, Workspace
from anchorty.schemas.requirements import GroundingReport, IntakeAnalysis, Requirements

ui.header("Create Agent", "Describe the assistant you need and give it the documents it may use. ANCHORTY interviews you, checks what the "
          "documents can actually support, then builds, tests and improves the agent - with every decision on record.", "Factory")

S = st.session_state
S.setdefault("ca_step", 1)
f = factory()
jobs = job_manager()


def reset() -> None:
    for k in [k for k in S if k.startswith("ca_")]:
        del S[k]
    S["ca_step"] = 1


def fail(msg: str) -> None:
    st.error(msg)
    if S.get("ca_run"):
        f.store.add_event(S["ca_run"], "error", msg, level="error", agent_id=S.get("ca_ws"))


def steps_bar(active: int) -> None:
    labels = ["Brief & documents", "Clarifying questions", "Requirements checkpoint", "Build, test & optimise"]
    html = "".join(
        f'<span class="anc-step {"now" if i + 1 == active else ("done" if i + 1 < active else "")}">{i + 1}. {lab}</span>' for i, lab in enumerate(labels)
    )
    st.markdown(f'<div class="anc-steps">{html}</div>', unsafe_allow_html=True)


def demo_sets() -> dict[str, str]:
    out = {}
    for d in sorted((ROOT / "demos").glob("*/documents")):
        if any(d.iterdir()):
            brief = (d.parent / "brief.txt").read_text(encoding="utf-8").strip() if (d.parent / "brief.txt").exists() else ""
            out[d.parent.name] = brief
    return out


steps_bar(S["ca_step"])

# ------------------------------------------------------------------------------------------- step 1
if S["ca_step"] == 1:
    demos = demo_sets()
    src = st.segmented_control("Knowledge source", ["Upload documents", "Use a bundled demo folder"], default="Upload documents")
    files: list[tuple[str, bytes]] = []
    default_brief = ""
    if src == "Use a bundled demo folder":
        if not demos:
            ui.empty("No demo folders found", "The demos/ directory has no document folders.")
        else:
            name = st.selectbox("Demo folder", list(demos))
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

    if files:
        loaded = [load_bytes(n, b) for n, b in files]
        st.markdown("**Document preview**")
        st.dataframe(pd.DataFrame([{"File": d.filename, "Type": d.kind, "Status": d.status, "Pages": len(d.pages), "Rows": len(d.rows),
                                    "Characters": d.char_count, "Problem": d.error or "; ".join(d.warnings)} for d in loaded]),
                     hide_index=True, use_container_width=True)
        for d in loaded:
            with st.expander(f"{d.filename} — {d.status}"):
                if d.kind == "csv" and d.ok:
                    st.dataframe(pd.DataFrame(d.rows[:12]), hide_index=True, use_container_width=True)
                elif d.ok:
                    st.text(d.text[:1500] + ("…" if len(d.text) > 1500 else ""))
                else:
                    st.error(d.error)
        readable = sum(d.ok for d in loaded)
    else:
        readable = 0

    c1, c2, _ = st.columns([1.3, 1.3, 3])
    can_start = bool(brief.strip()) and readable > 0
    interactive = c1.button("Start intake interview", type="primary", disabled=not can_start)
    unattended = c2.button("Run unattended", disabled=not can_start, help="No questions, default assumptions, auto-approved requirements - the review-day mode.")
    if not can_start:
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
            with st.status("Reading documents and interviewing the brief…", expanded=False):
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
    st.markdown(f"**What ANCHORTY understood:** {analysis.understood_purpose}  \n**Likely audience:** {analysis.audience_guess}")
    if analysis.ambiguities:
        st.markdown("**Open points it noticed:** " + "; ".join(analysis.ambiguities))
    provided: dict[str, str] = {}
    with st.form("clarify"):
        if not analysis.questions:
            st.info("The brief was clear enough - no clarifying questions were needed.")
        for q in analysis.questions:
            provided[q.id] = st.text_input(q.question, placeholder=f"Default if left blank: {q.default_assumption}", help=q.why_it_matters, key=f"ca_q_{q.id}")
        st.caption(f"{len(analysis.questions)} of at most 5 questions. Blank answers use the stated default, which is recorded as an assumption.")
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
    st.markdown("Review and edit the requirements. Nothing is generated until you approve.")
    left, right = st.columns([1.1, 1], gap="large")
    with left:
        name = st.text_input("Agent name", req.agent_name)
        purpose = st.text_area("Purpose", req.purpose, height=80)
        audience = st.text_input("Audience", req.audience)
        tone = st.text_input("Tone", req.tone)
        answer_topics = st.text_area("Must answer (one per line)", "\n".join(req.must_answer_topics), height=150)
        refuse_topics = st.text_area("Must refuse (one per line)", "\n".join(req.must_refuse_topics), height=110)
        if req.relevant_tools:
            st.caption("Tools requested: " + ", ".join(t.tool_id for t in req.relevant_tools) + " - the generator's evidence gate makes the final call.")
        if req.assumptions:
            with st.expander("Assumptions on record"):
                for a in req.assumptions:
                    st.markdown(f"- {a}")
    with right:
        st.markdown(f"**Groundability** · coverage {ui.pct(grounding.coverage_ratio)}")
        st.caption(grounding.summary)
        for t in grounding.topics:
            tone_ = {"supported": "ok", "partial": "warn", "unsupported": "bad"}[t.status]
            st.markdown(f"{ui.chip_html(t.status, tone_)} **{t.topic}**", unsafe_allow_html=True)
            for e in t.evidence:
                if e.verified:
                    ui.quote(e.quote, e.source)
            if t.status != "supported" and (t.missing_information or t.downgraded):
                st.caption(t.missing_information or "Auditor's claim could not be verified against the documents.")
        if grounding.recommended_documents:
            st.markdown("**To close the gaps, add:**")
            for r in grounding.recommended_documents:
                st.markdown(f"- {r}")
    ui.rule()
    o1, o2, o3 = st.columns(3)
    tournament = o1.toggle("Prompt tournament", value=True, help="Generate alternative prompts and let a subset of the eval set pick the winner.")
    redteam = o2.toggle("Undertow red-team", value=True, help="Attack the finished agent where the knowledge graph found weak spots.")
    ablation = o3.toggle("Undertow ablation", value=False, help="Extra evaluation pass without Undertow's hardening, to measure its effect.")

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
    if b1.button("Approve and build agent", type="primary"):
        new = edited()
        if not new.must_answer_topics:
            st.error("At least one must-answer topic is required.")
        else:
            new.approved_by_human = True
            ws = f.workspace(S["ca_ws"])
            if new.must_answer_topics != req.must_answer_topics:
                with st.status("Topics changed - re-checking groundability…"):
                    grounding = f.assess_grounding(ws, f.documents(ws), new, S["ca_run"])
            f.store.add_event(S["ca_run"], "requirements", f"Requirements approved by requester ({len(new.human_edits)} edit(s))", data={"edits": new.human_edits}, agent_id=ws.agent_id)
            jobs.start_build(f, ws, new, grounding, S["ca_run"], BuildOptions(tournament=tournament, redteam=redteam, ablation=ablation))
            S["ca_step"] = 4
            st.rerun()
    if b2.button("Re-check groundability"):
        new = edited()
        ws = f.workspace(S["ca_ws"])
        try:
            with st.status("Checking the edited topics against the documents…"):
                g = f.assess_grounding(ws, f.documents(ws), new, S["ca_run"])
            S.update(ca_req=new.model_dump(), ca_grounding=g.model_dump())
            st.rerun()
        except LLMError as exc:
            fail(f"Groundability check failed: {exc}")
    if b3.button("Discard"):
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
        seen = [e["stage"] for e in events if e["level"] == "stage"]
        current = run.get("stage", "")
        status = run.get("status", "running")
        chips = []
        for s in STAGES:
            if s not in seen and s != current:
                continue
            cls = "err" if status == "failed" and s == current else ("now" if s == current and status == "running" else "done")
            chips.append(f'<span class="anc-step {cls}">{STAGE_LABELS[s]}</span>')
        st.markdown(f'<div class="anc-steps">{"".join(chips) or "<span class=anc-muted>starting…</span>"}</div>', unsafe_allow_html=True)
        prog = [e for e in events if e["level"] == "progress"]
        if status == "running":
            last = prog[-1]["message"] if prog else ""
            st.markdown(f"**{STAGE_LABELS.get(current, current or 'Starting')}** {ui.chip_html('running', 'accent')}  \n<span class='anc-muted'>{last}</span>", unsafe_allow_html=True)
        notable = [e for e in events if e["level"] not in ("progress", "stage")][-8:]
        for e in reversed(notable):
            tone = {"error": "bad", "warning": "warn", "success": "ok"}.get(e["level"], "neutral")
            st.markdown(f"{ui.chip_html(e['stage'], tone)} {e['message']}", unsafe_allow_html=True)
        job = jobs.get(run_id)
        return status != "running" or (job is not None and not job.alive)

    run = f.store.get_run(run_id) or {}
    if run.get("status", "running") == "running" and (jobs.get(run_id) is None or jobs.get(run_id).alive):
        st.info("The factory is working. You can leave this page - the run continues in the background and appears in the Agent Library.")

        @st.fragment(run_every="2s")
        def live() -> None:
            if stage_view():
                st.rerun(scope="app")

        live()
    else:
        stage_view()
        agent = f.store.get_agent(agent_id) or {}
        halt = ui.load_json(Workspace(agent_id, f.workspace(agent_id).root).artifact("run_halt.json"))
        if halt:
            st.warning(f"**Stopped during {halt['stage']}.** {halt['summary']}\n\n{halt['retry_hint']}")
        elif run.get("status") in ("succeeded", "stopped_budget", "stopped_quota"):
            sc = ui.load_json(Workspace(agent_id, f.workspace(agent_id).root).artifact("scorecard.json")) or {}
            st.success(f"{agent.get('name')} is built. Final score {ui.score(agent.get('final_score'))} · readiness "
                       f"{(agent.get('readiness') or '').replace('_', ' ')} · {sc.get('eval_cases', '?')} generated test cases.")
            if run.get("status") in ("stopped_budget", "stopped_quota"):
                st.warning("The models ran out before every stage finished; the report lists what was skipped and why.")
            S["selected_agent"] = agent_id
            c1, c2, c3, c4 = st.columns(4)
            if c1.button("Chat with the agent", type="primary"):
                st.switch_page("frontend/pages/runtime.py")
            if c2.button("Quality report"):
                st.switch_page("frontend/pages/reports.py")
            if c3.button("Undertow analysis"):
                st.switch_page("frontend/pages/undertow.py")
            if c4.button("Create another"):
                reset()
                st.rerun()
        else:
            job = jobs.get(run_id)
            st.error(f"The run did not complete: {run.get('error') or (job.error if job else 'unknown error')}")
            if (Workspace(agent_id, f.workspace(agent_id).root).artifact("eval_generation_failure.json")).exists():
                st.caption("The evaluation generator could not verify enough test cases; its report is in the agent's artifacts.")
            if st.button("Start over"):
                reset()
                st.rerun()
