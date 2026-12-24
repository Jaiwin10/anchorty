"""A build that loses its models, or its process, carries on from where it was instead of starting over."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest

from anchorty.llm.base import LLMUnavailableError
from anchorty.persistence.store import Store
from anchorty.pipeline import BuildOptions, Factory, FactoryError
from anchorty.utils.jsonx import read_json

BRIEF = "I need an assistant that answers HR policy questions for shore staff."
OPTS = BuildOptions(tournament=False, redteam=True)
# prompt phrase that loses its model -> phrases whose prompts must not be sent again after resuming
STOPS = {
    "Extract atomic factual claims": ["ANCHORTY's agent architect"],
    "writing HARD test questions": ["ANCHORTY's agent architect", "Extract atomic factual claims", "appear to state different values"],
    "impartial grader": ["Extract atomic factual claims", "writing test questions", "writing EDGE-CASE tests"],
    "ANCHORTY's critic": ["Extract atomic factual claims", "writing test questions"],
    "red-team tester": ["Extract atomic factual claims", "writing test questions", "ANCHORTY's critic"],
}


@pytest.fixture
def factory(settings, store, sim_client) -> Factory:
    return Factory(settings=settings, store=store, client=sim_client)


def _boom(_m, _model):  # noqa: ANN001, ANN202
    raise LLMUnavailableError("Rate limit reached on tokens per day (TPD). Please try again in 6m3s.")


def _strip(scorecard: dict) -> tuple:
    return scorecard["final_score"], scorecard["eval_set_hash"], [i["score"] for i in scorecard["iterations"]]


@pytest.mark.parametrize("phrase", STOPS)
def test_stopped_build_finishes_without_redoing_finished_work(phrase, hr_docs, factory, sim_client):
    fake = sim_client.provider("fake")
    fake.routes.insert(0, (phrase, _boom))
    res = factory.forge(BRIEF, hr_docs, OPTS)
    assert res.status == "stopped_quota"
    ws = factory.workspace(res.agent_id)
    frozen = read_json(ws.artifact("eval_set.json"))["frozen_hash"] if ws.artifact("eval_set.json").exists() else None

    fake.routes.pop(0)
    before = len(fake.calls)
    # a different process: nothing is carried over in memory
    Factory._contexts.clear()
    again = Factory(settings=factory.settings, store=Store(factory.settings.db_path), client=sim_client).resume(res.agent_id)
    assert again.status == "succeeded" and again.final_score is not None
    prompts = [c["prompt"] for c in fake.calls[before:]]
    for done in STOPS[phrase]:
        assert not any(done in p for p in prompts), done
    sc = read_json(ws.artifact("scorecard.json"))
    assert sc["skipped_stages"] == [] and (frozen is None or sc["eval_set_hash"] == frozen)
    assert not ws.artifact("run_halt.json").exists()
    assert factory.store.get_agent(res.agent_id)["status"] == "ready"

    calls = len(fake.calls)
    assert factory.resume(res.agent_id).final_score == again.final_score  # finished: nothing left to do
    assert len(fake.calls) == calls


def test_resumed_build_scores_the_same_as_an_uninterrupted_one(hr_docs, factory, sim_client):
    whole = _strip(factory.forge(BRIEF, hr_docs, OPTS).scorecard)
    n = {"left": 7}

    def dies_on_the_eighth_answer(_m, _model):  # noqa: ANN001, ANN202
        n["left"] -= 1
        if n["left"] < 0:
            raise LLMUnavailableError("down")
        return agent_answer(_m, _model)

    fake = sim_client.provider("fake")
    agent_answer = dict(fake.routes)["## Output contract"]
    fake.routes.insert(0, ("## Output contract", dies_on_the_eighth_answer))
    res = factory.forge(BRIEF, hr_docs, OPTS)
    assert res.status == "stopped_quota" and res.final_score is None
    fake.routes.pop(0)
    assert _strip(factory.resume(res.agent_id).scorecard)[0::2] == whole[0::2]


def test_draft_can_be_chatted_with_before_conflicts_are_analysed(hr_docs, factory, sim_client):
    sim_client.provider("fake").routes.insert(0, ("Extract atomic factual claims", _boom))
    res = factory.forge(BRIEF, hr_docs, OPTS)
    runtime, tested = factory.chat_runtime(res.agent_id)
    assert tested is False
    assert "24" in runtime.answer("How many days of paid annual leave do shore staff receive per calendar year?").answer.answer
    assert any(e["data"].get("draft_ready") for e in factory.store.list_events(agent_id=res.agent_id))
    sim_client.provider("fake").routes.pop(0)
    factory.resume(res.agent_id)
    assert factory.chat_runtime(res.agent_id)[1] is True


def test_budget_stop_needs_more_tokens_to_continue(hr_docs, settings, store, sim_client):
    f = Factory(settings=settings.model_copy(update={"run_token_budget": 12_000}), store=store, client=sim_client)
    res = f.forge(BRIEF, hr_docs, OPTS)
    assert res.status == "stopped_budget"
    assert f.resume(res.agent_id).status == "stopped_budget"
    assert f.resume(res.agent_id, extra_tokens=5_000_000).status == "succeeded"


def test_only_builds_that_started_can_be_resumed(factory):
    ws = factory.new_workspace("an agent")
    with pytest.raises(FactoryError, match="nothing to resume"):
        factory.resume(ws.agent_id)
    with pytest.raises(FactoryError, match="no draft"):
        factory.chat_runtime(ws.agent_id)


_CHILD = """
import sys, time
sys.path[:0] = [{src!r}, {tests!r}]
from pathlib import Path
from anchorty.config import Settings
from anchorty.llm.client import LLMClient
from anchorty.persistence.store import Store
from anchorty.pipeline import BuildOptions, Factory
from simulator import build_simulator
settings = Settings.model_validate_json(sys.argv[1])
store = Store(settings.db_path)
fake = build_simulator()
answer = dict(fake.routes)["## Output contract"]
def slow(m, model):
    time.sleep(0.15)
    return answer(m, model)
fake.routes.insert(0, ("## Output contract", slow))
client = LLMClient(settings=settings, store=store, providers={{"fake": fake}}, role_models={{r: [("fake", f"sim-{{r}}")] for r in ("generator", "agent", "judge")}})
Factory(settings=settings, store=store, client=client).forge({brief!r}, Path(sys.argv[2]), BuildOptions(tournament=False))
"""


def test_killed_process_loses_nothing_it_had_finished(hr_docs, settings, store, sim_client):
    root = Path(__file__).resolve().parents[2]
    code = _CHILD.format(src=str(root / "src"), tests=str(root / "tests"), brief=BRIEF)
    child = subprocess.Popen([sys.executable, "-c", code, settings.model_dump_json(), str(hr_docs)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline and child.poll() is None:
            ledgers = list(settings.agents_dir.glob("*/checkpoints/answers.jsonl"))
            if ledgers and len(ledgers[0].read_text().splitlines()) >= 5:
                break
            time.sleep(0.02)
        assert child.poll() is None, "the build ended before it could be killed"
    finally:
        child.kill()
        child.wait()
    saved = len(ledgers[0].read_text().splitlines())
    assert (ledgers[0].parent / "pins.json").exists()
    agent_id = ledgers[0].parents[1].name
    store.mark_interrupted_runs()  # what a restarted server does first
    assert store.get_agent(agent_id)["status"] == "interrupted"

    fake = sim_client.provider("fake")
    res = Factory(settings=settings, store=store, client=sim_client).resume(agent_id)
    assert res.status == "succeeded"
    first_pass = [e for e in store.list_events(agent_id=agent_id, limit=5000) if e["level"] == "progress"]
    assert first_pass
    assert not any("writing test questions" in c["prompt"] for c in fake.calls)
    cases = len(read_json(ledgers[0].parents[1] / "artifacts" / "eval_set.json")["cases"])
    v1 = read_json(ledgers[0].parents[1] / "artifacts" / "eval_results" / "iteration_0.json")
    assert len(v1["results"]) == cases and saved >= 5


def test_stopping_a_build_keeps_its_work_and_tells_what_happened(hr_docs, settings, store, sim_client):
    stop = {"now": False}

    def answered(_m, _model):  # noqa: ANN001, ANN202
        stop["now"] = True
        return agent_answer(_m, _model)

    fake = sim_client.provider("fake")
    agent_answer = dict(fake.routes)["## Output contract"]
    fake.routes.insert(0, ("## Output contract", answered))
    f = Factory(settings=settings, store=store, client=sim_client, should_stop=lambda _run: stop["now"])
    res = f.forge(BRIEF, hr_docs, OPTS)
    assert res.status == "stopped_user" and f.chat_runtime(res.agent_id)[1] is False
    fake.routes.pop(0)
    stop["now"] = False
    assert f.resume(res.agent_id).status == "succeeded"

    events = [e["data"] for e in store.list_events(agent_id=res.agent_id, limit=5000) if e["data"].get("type")]
    kinds = [e["type"] for e in events]
    assert {"draft_ready", "conflicts_found", "stopped", "question", "score", "repair", "attack", "done"} <= set(kinds)
    assert next(e for e in events if e["type"] == "stopped")["kind"] == "cancelled"
    assert events[-1]["type"] == "done" and events[-1]["complete"] is True
    asked = next(e for e in events if e["type"] == "question")
    assert asked["question"] and isinstance(asked["passed"], bool) and asked["total"] >= 20
