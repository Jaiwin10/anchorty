"""UI tests: every page renders against a real (simulator-built) agent library without exceptions,
and the key interactive flows work. Uses Streamlit's headless AppTest harness."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PAGES = ["overview", "walkthrough", "create_agent", "library", "runtime", "evaluations", "optimization", "undertow", "reports", "tools", "settings_page"]


@pytest.fixture(scope="module")
def ui_env(tmp_path_factory):
    import conftest as C
    from simulator import build_simulator

    from anchorty.config import Settings, get_settings, reset_settings_cache
    from anchorty.llm import client as client_mod
    from anchorty.llm.client import LLMClient
    from anchorty.persistence.store import Store
    from anchorty.pipeline import BuildOptions, Factory

    tmp = tmp_path_factory.mktemp("ui")
    data = tmp / "data"
    saved = {k: os.environ.get(k) for k in ("ANCHORTY_DATA_DIR", "ANCHORTY_EMBEDDER", "ANCHORTY_VECTOR_BACKEND", "ANCHORTY_LLM_PROVIDER",
                                            "ANCHORTY_FALLBACK_PROVIDER", "OLLAMA_BASE_URL")}
    os.environ.update({"ANCHORTY_DATA_DIR": str(data), "ANCHORTY_EMBEDDER": "hashing", "ANCHORTY_VECTOR_BACKEND": "numpy",
                       "ANCHORTY_LLM_PROVIDER": "ollama", "ANCHORTY_FALLBACK_PROVIDER": "none", "OLLAMA_BASE_URL": "http://127.0.0.1:9"})
    reset_settings_cache()
    data.mkdir(parents=True, exist_ok=True)
    s = Settings(data_dir=data, embedder="hashing", vector_backend="numpy", min_eval_cases=20, llm_cache=False,
                 default_chunk_size=400, default_chunk_overlap=60)
    store = Store(s.db_path)
    sim = LLMClient(settings=s, store=store, providers={"fake": build_simulator()}, role_models={r: [("fake", "x")] for r in ("generator", "agent", "judge")})
    docs = tmp / "docs"
    docs.mkdir()
    (docs / "leave_policy.txt").write_text(C.LEAVE)
    (docs / "employee_handbook.md").write_text(C.HANDBOOK)
    (docs / "allowances.csv").write_text(C.ALLOWANCES)
    res = Factory(s, store, sim).forge("I need an assistant that answers HR policy questions for shore staff.", docs, BuildOptions(ablation=True))
    sim.settings = get_settings()  # the UI's shared client becomes the simulator, so chat works offline
    client_mod._CLIENT = sim
    yield res
    client_mod._CLIENT = None
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    reset_settings_cache()


class _Page:
    """Runs a page inside the real app shell (app.py: theme, sidebar, st.navigation), so page links and the shared
    sidebar agent context behave exactly as in the browser."""

    def __init__(self, page: str) -> None:
        from streamlit.testing.v1 import AppTest

        self.page = f"frontend/pages/{page}.py"
        self.at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90)
        self.session_state = self.at.session_state

    def run(self):  # noqa: ANN201
        self.at.switch_page(self.page)
        self.at.run()
        return self

    def __getattr__(self, name: str):  # noqa: ANN204 - delegate element queries (button, chat_input, …) to AppTest
        return getattr(self.at, name)


def _app(page: str) -> _Page:
    return _Page(page)


@pytest.mark.parametrize("page", PAGES)
def test_page_renders(ui_env, page):
    at = _app(page)
    at.session_state["selected_agent"] = ui_env.agent_id
    at.run()
    assert not at.exception, [e.value for e in at.exception]


def test_runtime_chat_roundtrip(ui_env):
    at = _app("runtime")
    at.session_state["selected_agent"] = ui_env.agent_id
    at.run()
    at.chat_input[0].set_value("How many days of sick leave are shore staff entitled to?").run()
    assert not at.exception, [e.value for e in at.exception]
    texts = [md.value for m in at.chat_message for md in m.markdown]
    assert any("10 days" in t for t in texts)


def test_tool_sandbox_calculator(ui_env):
    at = _app("tools")
    at.run()
    at.selectbox[0].set_value("calculator").run()
    at.text_area[0].set_value('{"expression": "6*7"}').run()
    next(b for b in at.button if b.label == "Run tool").click().run()
    assert not at.exception
    assert any("42" in str(j.value) for j in at.json)


def test_settings_validation_rejects_bad_overlap(ui_env):
    at = _app("settings_page")
    at.run()
    next(n for n in at.number_input if n.label == "Chunk size").set_value(300)
    next(n for n in at.number_input if n.label == "Chunk overlap").set_value(400)
    next(b for b in at.button if b.label == "Save settings").click().run()
    assert not at.exception
    assert any("not saved" in e.value for e in at.error)


def test_create_agent_requires_brief_and_documents(ui_env):
    at = _app("create_agent")
    at.run()
    assert not at.exception
    assert next(b for b in at.button if b.label == "Start intake interview").disabled
