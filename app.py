"""ANCHORTY - Streamlit entry point.

Local:   streamlit run app.py
Hosted:  Streamlit Community Cloud runs this file; secrets come from the app's Secrets panel.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

st.set_page_config(page_title="Anchorty · Agent engineering", page_icon=":material/anchor:", layout="wide", initial_sidebar_state="expanded")

# Streamlit Cloud secrets -> environment (read by anchorty.config). Only known keys are copied; nothing is written to disk.
_SECRET_KEYS = (
    "GROQ_API_KEY", "GROQ_BASE_URL", "ANCHORTY_LLM_PROVIDER", "ANCHORTY_FALLBACK_PROVIDER", "ANCHORTY_GENERATOR_MODEL",
    "ANCHORTY_AGENT_MODEL", "ANCHORTY_JUDGE_MODEL", "ANCHORTY_GROQ_RPM", "ANCHORTY_GROQ_TPM", "OLLAMA_BASE_URL",
    "ANCHORTY_VECTOR_BACKEND", "ANCHORTY_EMBEDDER", "ANCHORTY_DATA_DIR", "ANCHORTY_RUN_TOKEN_BUDGET", "ANCHORTY_MIN_EVAL_CASES",
    "ANCHORTY_ENABLE_TOURNAMENT", "ANCHORTY_ENABLE_REDTEAM",
)
try:
    for _k in _SECRET_KEYS:
        if _k in st.secrets and not os.getenv(_k):
            os.environ[_k] = str(st.secrets[_k])
except FileNotFoundError:
    pass  # no secrets.toml locally: .env is used instead

from frontend import ui  # noqa: E402
from frontend.services import bootstrap  # noqa: E402

ui.inject_css()
ui.sidebar_brand()
st.session_state["_boot"] = bootstrap()

P = "frontend/pages/"
pages = {
    "Workspace": [
        st.Page(P + "overview.py", title="Overview", icon=":material/space_dashboard:", default=True),
        st.Page(P + "walkthrough.py", title="Guided walkthrough", icon=":material/route:"),
    ],
    "Build": [
        st.Page(P + "create_agent.py", title="Create agent", icon=":material/add_box:"),
        st.Page(P + "library.py", title="Agent library", icon=":material/inventory_2:"),
        st.Page(P + "runtime.py", title="Agent runtime", icon=":material/forum:"),
    ],
    "Quality": [
        st.Page(P + "evaluations.py", title="Evaluations", icon=":material/fact_check:"),
        st.Page(P + "optimization.py", title="Optimization", icon=":material/timeline:"),
        st.Page(P + "undertow.py", title="Undertow", icon=":material/waves:"),
        st.Page(P + "reports.py", title="Reports", icon=":material/description:"),
    ],
    "Platform": [
        st.Page(P + "tools.py", title="Tool registry", icon=":material/build:"),
        st.Page(P + "settings_page.py", title="Settings", icon=":material/tune:"),
    ],
}
st.navigation(pages).run()
