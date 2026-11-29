from __future__ import annotations

import html
from pathlib import Path

import streamlit as st
from frontend import ui
from frontend.data import Artifacts
from frontend.services import agent_picker, health

from anchorty.llm import LLMError
from anchorty.llm.client import get_client
from anchorty.runtime import AgentRuntime, RuntimeLoadError

ui.page_header("Agent runtime", "Talk to any generated agent. The runtime loads only that agent's definition, documents and tools, "
               "checks every citation against the evidence it retrieved, and declines what its documents do not cover.", "Build / Runtime")

agent = agent_picker()
if agent is None:
    ui.empty("No runnable agents", "Build an agent first; it appears here once its definition is written.")
    st.stop()


@st.cache_resource(show_spinner="Loading the agent and its knowledge index…", max_entries=6)
def load_runtime(agent_id: str, root: str, version: int) -> AgentRuntime:  # noqa: ARG001 - id and version key the cache
    return AgentRuntime.from_bundle(Path(root), get_client())


try:
    rt = load_runtime(agent["id"], agent["root_dir"], agent["current_version"])
except RuntimeLoadError as exc:
    ui.callout(str(exc), "bad", "This agent cannot be loaded")
    st.stop()

d = rt.definition
A = Artifacts(agent)
ui.agent_banner(agent, A.scorecard)
online = any(h["reachable"] for h in health())
hist_key = f"chat_{agent['id']}_{d.version}"
history: list[dict] = st.session_state.setdefault(hist_key, [])

info, chat = st.columns([1, 2.2], gap="large")
with info:
    ui.section("This agent")
    ui.table([{"Setting": "Knowledge", "Value": ", ".join(s.filename for s in d.knowledge.sources)},
              {"Setting": "Retrieval", "Value": f"{d.knowledge.retrieval.mode}, top {d.knowledge.retrieval.top_k}"},
              {"Setting": "Tools", "Value": ", ".join(t.tool_id for t in d.tools) or "none"},
              {"Setting": "Refuses", "Value": ", ".join(d.refusal_policy.must_refuse_topics[:4]) or "—"}])
    show_trace = st.toggle("Show execution trace", value=False)
    if st.button("New conversation", disabled=not history, icon=":material/restart_alt:"):
        st.session_state[hist_key] = []
        st.rerun()
    with st.expander("System prompt"):
        st.code(rt.system_prompt, language="markdown", wrap_lines=True)

    examples: list[str] = []
    if A.eval_set:
        by_cat: dict[str, list[str]] = {"answerable": [], "out_of_scope": [], "edge": []}
        for c in A.eval_set.cases:
            by_cat.setdefault(c.category, []).append(c.question)
        examples = by_cat["answerable"][:2] + by_cat["edge"][:1] + by_cat["out_of_scope"][:1]
    if examples:
        ui.section("Try a question", "taken from this agent's own test set")
        for i, q in enumerate(examples):
            if st.button(q, key=f"rt_ex_{i}", disabled=not online, use_container_width=True):
                st.session_state["rt_pending"] = q


def render_answer(m: dict) -> None:
    st.markdown(m["content"])
    meta = m.get("meta") or {}
    if meta.get("refused"):
        st.markdown(ui.badge_html("declined", "warn") + f" <span class='a-muted'>{html.escape(meta.get('refusal_reason') or '')}</span>",
                    unsafe_allow_html=True)
    for c in meta.get("citations", []):
        ui.quote(c.get("quote") or "(no quote)", f"{c['source']}{' · ' + c['chunk_id'] if c.get('chunk_id') else ''}")
    if meta.get("invalid"):
        st.caption(f"{len(meta['invalid'])} citation(s) removed because they did not match the retrieved evidence.")
    for tc in meta.get("tools", []):
        st.caption(f"tool {tc['tool']} {tc.get('arguments')} → {'ok' if tc.get('ok') else tc.get('error')}")
    if show_trace and meta.get("trace"):
        with st.expander("Execution trace"):
            st.json(meta["trace"], expanded=False)
    if meta.get("latency_ms"):
        st.caption(f"confidence {meta.get('confidence')} · {meta.get('latency_ms', 0):,} ms · {meta.get('tokens', 0):,} tokens")


with chat:
    if not online:
        ui.callout("No model provider is reachable, so the agent cannot answer right now. Its stored evaluation answers are on the "
                   "Evaluations page. Add GROQ_API_KEY or start Ollama, then use Re-check connections on the Overview.", "warn",
                   "Live answers unavailable")
    if not history:
        st.markdown(f"<div class='a-panel'><h4>{html.escape(d.name)}</h4><p class='a-muted'>{html.escape(d.purpose)}</p>"
                    f"<p class='a-muted'>Topics: {html.escape(', '.join(d.supported_topics[:8]) or 'its documents')}</p></div>",
                    unsafe_allow_html=True)
    for m in history:
        with st.chat_message(m["role"], avatar=":material/person:" if m["role"] == "user" else ":material/anchor:"):
            render_answer(m) if m["role"] == "assistant" else st.markdown(m["content"])

    q = st.chat_input(f"Ask {d.name}…", disabled=not online) or st.session_state.pop("rt_pending", None)
    if q:
        with st.chat_message("user", avatar=":material/person:"):
            st.markdown(q)
        plain = [{"role": h["role"], "content": h["content"]} for h in history]
        history.append({"role": "user", "content": q})
        with st.chat_message("assistant", avatar=":material/anchor:"):
            try:
                with st.spinner("Retrieving evidence and answering…"):
                    turn = rt.answer(q, plain)
                a = turn.answer
                msg = {"role": "assistant", "content": a.answer, "meta": {
                    "refused": a.refused, "refusal_reason": a.refusal_reason, "confidence": a.confidence,
                    "citations": [c.model_dump() for c in a.citations], "invalid": turn.invalid_citations,
                    "tools": [{k: v for k, v in c.items() if k != "result"} for c in turn.tool_calls], "trace": turn.trace,
                    "latency_ms": turn.latency_ms, "tokens": turn.tokens}}
            except LLMError as exc:
                msg = {"role": "assistant", "content": "The model could not be reached, so no answer was produced.",
                       "meta": {"refused": True, "refusal_reason": str(exc)[:200]}}
            render_answer(msg)
        history.append(msg)
