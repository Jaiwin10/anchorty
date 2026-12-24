from __future__ import annotations

import pandas as pd
import streamlit as st
from frontend import ui
from frontend.services import health, reload_configuration
from pydantic import ValidationError

from anchorty.config import get_settings, save_overrides
from anchorty.llm.client import get_client
from anchorty.persistence import get_store

ui.page_header("Settings", "Model providers and routing, retrieval defaults, evaluation thresholds and budgets. API keys are read from "
               "the environment only: they are never stored, displayed or written to reports.", "Platform / Settings")
s = get_settings()
store = get_store()

hs = health()
ui.kpis([*((h["provider"], "reachable" if h["reachable"] else "unreachable", h["detail"][:60], "ok" if h["reachable"] else "bad") for h in hs),
         ("Groq API key", "configured" if s.has_groq_key() else "not set", "value never shown", "ok" if s.has_groq_key() else "warn")])
if not s.has_groq_key():
    ui.callout("Local: add GROQ_API_KEY=… to the .env file in the project root and restart. Streamlit Community Cloud: App settings → "
               "Secrets → GROQ_API_KEY = \"…\". Without a key, stored results stay browsable but building and chatting are disabled.",
               "warn", "No Groq key")
c1, c2 = st.columns([3, 1])
c1.markdown("<span class='a-muted'>Routing (primary → fallback): " + " · ".join(f"{r}: <span class='a-mono'>{' → '.join(c)}</span>"
            for r, c in get_client().describe_routes().items()) + "</span>", unsafe_allow_html=True)
if c2.button("Re-check connections", width="stretch"):
    health.clear()
    st.rerun()
for h in hs:
    if h["models"]:
        with st.expander(f"{len(h['models'])} models available on {h['provider']}"):
            st.write(", ".join(h["models"]))

with st.form("settings"):
    ui.section("Models", "the judge should be a different model family from the agent")
    a, b = st.columns(2)
    provider = a.selectbox("Primary provider", ["groq", "gemini", "ollama"], index=["groq", "gemini", "ollama"].index(s.llm_provider))
    fallback = b.selectbox("Fallback provider", ["ollama", "none"], index=["ollama", "none"].index(s.fallback_provider))
    gen = a.text_input("Generator model (Groq)", s.generator_model)
    agent = b.text_input("Agent model (Groq)", s.agent_model)
    judge = a.text_input("Judge model (Groq) - use a different family", s.judge_model)
    oll = b.text_input("Ollama model", s.ollama_model)
    oll_j = a.text_input("Ollama judge model", s.ollama_judge_model)
    rpm = b.number_input("Groq requests/min per model", 1, 10000, s.groq_rpm)
    tpm = a.number_input("Groq tokens/min per model", 500, 10_000_000, s.groq_tpm, step=500)
    ui.section("Retrieval defaults", "used for new builds; the generator may tune them per agent")
    c1, c2, c3, c4, c5 = st.columns(5)
    emb = c1.selectbox("Embedder", ["onnx-minilm", "hashing"], index=["onnx-minilm", "hashing"].index(s.embedder))
    vec = c2.selectbox("Vector store", ["chroma", "numpy"], index=["chroma", "numpy"].index(s.vector_backend))
    size = c3.number_input("Chunk size", 200, 4000, s.default_chunk_size, step=50)
    overlap = c4.number_input("Chunk overlap", 0, 1000, s.default_chunk_overlap, step=10)
    topk = c5.number_input("Top-k", 1, 20, s.default_top_k)
    ui.section("Evaluation and budget")
    d1, d2, d3, d4, d5 = st.columns(5)
    iters = d1.number_input("Max optimisation iterations", 0, 3, s.max_iterations)
    thr = d2.number_input("Pass threshold", 0.0, 1.0, float(s.pass_threshold), step=0.05)
    ncase = d3.number_input("Target eval cases", 20, 80, s.min_eval_cases)
    budget = d4.number_input("Token budget per run", 10_000, 5_000_000, s.run_token_budget, step=10_000)
    gain = d5.number_input("Min gain per iteration", 0.0, 0.5, float(s.min_iteration_gain), step=0.01)
    e1, e2, e3 = st.columns(3)
    cache = e1.toggle("LLM response cache", s.llm_cache)
    tour = e2.toggle("Prompt tournament", s.enable_tournament)
    red = e3.toggle("Undertow red-team", s.enable_redteam)
    if st.form_submit_button("Save settings", type="primary"):
        try:
            save_overrides({
                "llm_provider": provider, "fallback_provider": fallback, "generator_model": gen.strip(), "agent_model": agent.strip(),
                "judge_model": judge.strip(), "ollama_model": oll.strip(), "ollama_judge_model": oll_j.strip(), "groq_rpm": int(rpm), "groq_tpm": int(tpm),
                "embedder": emb, "vector_backend": vec, "default_chunk_size": int(size), "default_chunk_overlap": int(overlap), "default_top_k": int(topk),
                "max_iterations": int(iters), "pass_threshold": float(thr), "min_eval_cases": int(ncase), "run_token_budget": int(budget),
                "min_iteration_gain": float(gain), "llm_cache": cache, "enable_tournament": tour, "enable_redteam": red,
            })
            reload_configuration()
            st.success("Settings saved and applied to new runs.")
        except (ValidationError, ValueError) as exc:
            st.error(f"Settings not saved: {exc}")

ui.section("Usage and cache", "every model call is recorded with tokens and latency")
usage = store.llm_usage()
if usage:
    st.dataframe(pd.DataFrame(usage), hide_index=True, width="stretch")
else:
    st.caption("No model calls recorded yet.")
col1, col2 = st.columns([1, 4])
col1.metric("Cached responses", f"{store.cache_size():,}")
if col2.button("Clear response cache"):
    n = store.cache_clear()
    st.success(f"Removed {n} cached responses.")
with st.expander("Effective configuration (secrets masked)"):
    st.json(s.public_dict())
