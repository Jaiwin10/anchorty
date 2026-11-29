"""Process-wide services for the UI: settings, store, LLM client, factory and the background job manager."""

from __future__ import annotations

import threading
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path

import streamlit as st

from anchorty.config import get_settings, reset_settings_cache
from anchorty.llm.client import get_client, reset_client
from anchorty.persistence.store import get_store
from anchorty.pipeline import BuildOptions, Factory, Workspace
from anchorty.schemas.requirements import GroundingReport, Requirements

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Job:
    run_id: str
    agent_id: str
    kind: str
    started: float = field(default_factory=time.time)
    thread: threading.Thread | None = None
    error: str | None = None
    result: object | None = None

    @property
    def alive(self) -> bool:
        return bool(self.thread and self.thread.is_alive())


class JobManager:
    """Runs long factory phases in background threads; progress is read back from the event store."""

    def __init__(self) -> None:
        self.jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def _start(self, job: Job, target) -> Job:  # noqa: ANN001
        def runner() -> None:
            try:
                job.result = target()
                store = get_store()
                run = store.get_run(job.run_id)
                if run and run["status"] == "running":
                    store.finish_run(job.run_id, "succeeded")
            except Exception as exc:  # surfaced in the UI and the audit log; never silently dropped
                job.error = f"{type(exc).__name__}: {exc}"
                store = get_store()
                store.add_event(job.run_id, "error", job.error, level="error", data={"trace": traceback.format_exc()[-2000:]}, agent_id=job.agent_id)
                store.finish_run(job.run_id, "failed", error=job.error)
                if job.kind == "build":
                    store.update_agent(job.agent_id, status="failed")

        job.thread = threading.Thread(target=runner, name=f"anchorty-{job.kind}-{job.run_id}", daemon=True)
        with self._lock:
            self.jobs[job.run_id] = job
        job.thread.start()
        return job

    def start_build(self, factory: Factory, ws: Workspace, req: Requirements, grounding: GroundingReport, run_id: str, opts: BuildOptions) -> Job:
        def target():  # noqa: ANN202
            docs = factory.documents(ws)
            res = factory.phase_build(ws, docs, req, grounding, run_id, opts)
            factory.store.finish_run(run_id, res.status, {"final_score": res.final_score, "readiness": res.readiness})
            return res

        return self._start(Job(run_id, ws.agent_id, "build"), target)

    def start_task(self, kind: str, run_id: str, agent_id: str, fn) -> Job:  # noqa: ANN001
        return self._start(Job(run_id, agent_id, kind), fn)

    def get(self, run_id: str) -> Job | None:
        return self.jobs.get(run_id)

    def active(self) -> list[Job]:
        return [j for j in self.jobs.values() if j.alive]


@st.cache_resource(show_spinner=False)
def job_manager() -> JobManager:
    return JobManager()


@st.cache_resource(show_spinner=False)
def _bootstrap() -> dict:
    """Runs once per server process: mark runs orphaned by a restart, seed demo agents into an empty library."""
    from anchorty.pipeline.library import seed_demos

    settings = get_settings()
    store = get_store(settings.db_path)
    interrupted = store.mark_interrupted_runs()
    seeded = []
    try:
        seeded = seed_demos(ROOT / "demos", settings, store)
    except Exception as exc:  # a broken demo bundle must not take the whole app down; it is reported on Overview
        return {"interrupted": interrupted, "seeded": [], "seed_error": str(exc)}
    return {"interrupted": interrupted, "seeded": seeded, "seed_error": None}


def bootstrap() -> dict:
    return _bootstrap()


def factory() -> Factory:
    return Factory(settings=get_settings(), store=get_store(), client=get_client())


def reload_configuration() -> None:
    reset_settings_cache()
    reset_client()
    health.clear()


@st.cache_data(ttl=60, show_spinner=False)
def health() -> list[dict]:
    return [h.model_dump() for h in get_client().health()]


def agent_paths(agent: dict) -> tuple[Path, Path]:
    root = Path(agent["root_dir"])
    return root, root / "artifacts"


def agents_with_artifacts() -> list[dict]:
    out = []
    for a in get_store().list_agents():
        if (Path(a["root_dir"]) / "artifacts" / "agent_definition.json").exists():
            out.append(a)
    return out


def agent_label(a: dict) -> str:
    tag = "demo" if a.get("origin") == "demo" else f"v{a.get('current_version') or 0}"
    return f"{a['name']}  ·  {tag}"


def agent_picker(label: str = "Working on", key: str = "agent_pick", require_artifacts: bool = True) -> dict | None:
    """One agent context shared by every quality page, rendered in the sidebar so switching pages keeps the selection."""
    agents = agents_with_artifacts() if require_artifacts else get_store().list_agents()
    if not agents:
        return None
    agents.sort(key=lambda a: (a.get("final_score") is None, a.get("origin") != "demo", a["name"]))  # scored demos first
    by_id = {a["id"]: a for a in agents}
    pre = st.session_state.get("selected_agent")
    ids = list(by_id)
    with st.sidebar:
        st.markdown(f'<div class="a-side-k">{label}</div>', unsafe_allow_html=True)
        choice = st.selectbox(label, ids, index=ids.index(pre) if pre in ids else 0, key=key, label_visibility="collapsed",
                              format_func=lambda i: agent_label(by_id[i]))
    st.session_state["selected_agent"] = choice
    return by_id[choice]
