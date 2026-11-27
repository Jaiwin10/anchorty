from __future__ import annotations

import streamlit as st
from frontend import ui
from frontend.services import agent_picker

from anchorty.llm import LLMError
from anchorty.llm.client import get_client
from anchorty.runtime import AgentRuntime, RuntimeLoadError

ui.header("Agent Runtime", "Talk to any generated agent. It loads only its own definition, documents and tools - exactly as it would in production.", "Factory")

agent = agent_picker()
if agent is None:
    ui.empty("No runnable agents", "Build an agent first; it appears here once its definition is written.")
    st.stop()


@st.cache_resource(show_spinner="Loading agent and knowledge index…", max_entries=6)
def load_runtime(agent_id: str, root: str, version: int) -> AgentRuntime:
    from pathlib import Path

    return AgentRuntime.from_bundle(Path(root), get_client())


try:
    rt = load_runtime(agent["id"], agent["root_dir"], agent["current_version"])
except RuntimeLoadError as exc:
    st.error(f"This agent cannot be loaded: {exc}")
    st.stop()

d = rt.definition
hist_key = f"chat_{agent['id']}_{d.version}"
st.session_state.setdefault(hist_key, [])
history: list[dict] = st.session_state[hist_key]

with st.sidebar:
    st.markdown(f"**{d.name}** · v{d.version}")
    st.caption(d.purpose)
    st.markdown("Tools: " + (", ".join(t.tool_id for t in d.tools) or "none"))
    st.markdown(f"Retrieval: {d.knowledge.retrieval.mode}, top-{d.knowledge.retrieval.top_k}")
    st.markdown("Knowledge: " + ", ".join(s.filename for s in d.knowledge.sources))
    show_trace = st.toggle("Show execution trace", value=False)
    if st.button("New conversation"):
        st.session_state[hist_key] = []
        st.rerun()
    with st.expander("System prompt"):
        st.code(rt.system_prompt, language="markdown", wrap_lines=True)

if not history:
    topics = ", ".join(d.supported_topics[:6])
    st.markdown(f"<div class='anc-card'><h4>{d.name}</h4><span class='anc-muted'>{d.purpose}<br/>Ask about: {topics or 'its documents'}."
                f" It cites every fact and declines what its documents do not cover.</span></div>", unsafe_allow_html=True)


def render_answer(m: dict) -> None:
    st.markdown(m["content"])
    meta = m.get("meta") or {}
    if meta.get("refused"):
        st.markdown(ui.chip_html("declined", "warn") + f" <span class='anc-muted'>{meta.get('refusal_reason') or ''}</span>", unsafe_allow_html=True)
    if meta.get("citations"):
        with st.expander(f"Sources ({len(meta['citations'])})"):
            for c in meta["citations"]:
                ui.quote(c.get("quote") or "(no quote)", f"{c['source']}{' · ' + c['chunk_id'] if c.get('chunk_id') else ''}")
    if meta.get("invalid"):
        st.caption(f"{len(meta['invalid'])} citation(s) removed because they did not match retrieved evidence.")
    for tc in meta.get("tools", []):
        st.caption(f"tool `{tc['tool']}` {tc.get('arguments')} → {'ok' if tc.get('ok') else tc.get('error')}")
    if show_trace and meta.get("trace"):
        with st.expander("Execution trace"):
            st.json(meta["trace"], expanded=False)
    if meta:
        st.caption(f"confidence {meta.get('confidence')} · {meta.get('latency_ms', 0)} ms · {meta.get('tokens', 0)} tokens")


for m in history:
    with st.chat_message(m["role"]):
        render_answer(m) if m["role"] == "assistant" else st.markdown(m["content"])

q = st.chat_input(f"Ask {d.name}…")
if q:
    with st.chat_message("user"):
        st.markdown(q)
    plain = [{"role": h["role"], "content": h["content"]} for h in history]
    history.append({"role": "user", "content": q})
    with st.chat_message("assistant"):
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
            msg = {"role": "assistant", "content": f"The model could not be reached: {exc}", "meta": {"refused": True, "refusal_reason": "runtime error"}}
        render_answer(msg)
    history.append(msg)
