"""Trying another model on the agent's own tests, and switching to it."""

from __future__ import annotations

import json

import pytest
from hosted import drain
from test_api import _code, app, browser  # noqa: F401 - fixtures
from test_share import ASK, owner  # noqa: F401 - fixtures

from anchorty.llm.base import LLMUnavailableError
from anchorty.server import trials


@pytest.fixture
def models_differ(service):  # noqa: ANN001, ANN201
    """small-model declines everything; big-model answers like the usual one."""
    fake = service.clients.fake
    usual = dict(fake.routes)["## Output contract"]

    def answer(m, model):  # noqa: ANN001, ANN202
        if model == "small-model":
            return json.dumps({"type": "final", "answer": "I can't help with that.", "citations": [], "refused": True, "refusal_reason": "?", "confidence": "low"})
        return usual(m, model)

    fake.routes.insert(0, ("## Output contract", answer))
    return fake


def _asked(fake, model: str) -> int:  # noqa: ANN001
    return sum(c["model"] == model for c in fake.calls)


def test_a_trial_compares_without_touching_the_agent(owner, worker, models_differ):  # noqa: F811
    c, url = owner
    before = c.get(url).json()
    trial = c.post(f"{url}/trials", json={"model": "small-model"}).json()
    assert trial["status"] == "waiting"
    assert _code(c.post(f"{url}/trials", json={"model": "big-model"})) == (409, "busy")
    drain(worker)
    got = c.get(f"{url}/trials").json()
    [t] = got["trials"]
    assert t["status"] == "done" and t["current_version"] is True
    assert t["result"]["score"] < got["current"]["score"] and t["result"]["worse"] and t["result"]["by_type"]["answers"]["passed"] == 0
    assert t["result"]["tokens_used"] > 0 and got["current"]["tokens_per_answer"] > 0
    assert t["result"]["seconds_per_answer"] == 0.0  # the simulator says one millisecond per call, however long it really took
    after = c.get(url).json()
    assert {k: after[k] for k in ("stage", "version", "verdict", "score", "needs_retest")} == {k: before[k] for k in ("stage", "version", "verdict", "score", "needs_retest")}
    assert "24" in c.post(f"{url}/chat", json=ASK).json()["message"]["text"]


def test_switching_goes_live_only_after_the_retest(owner, worker, models_differ):  # noqa: F811
    c, url = owner
    switched = c.put(f"{url}/model", json={"model": "small-model"}).json()
    assert switched["model"] == "small-model" and switched["needs_retest"] is True
    assert c.post(f"{url}/chat", json=ASK).json()["message"]["declined"] is False
    assert _asked(models_differ, "small-model") == 0
    n = len(models_differ.calls)
    c.post(f"{url}/resume")
    drain(worker)
    agent = c.get(url).json()
    assert agent["version"] == 2 and agent["needs_retest"] is False and agent["score"] < 0.7
    assert not any("agent architect" in x["prompt"] or "writing test questions" in x["prompt"] for x in models_differ.calls[n:])
    assert c.post(f"{url}/chat", json=ASK).json()["message"]["declined"] is True
    assert c.get(f"{url}/trials").json()["current"]["model"] == "small-model"
    back = c.post(f"{url}/versions/1/restore").json()
    assert back["needs_retest"] is True and c.post(f"{url}/chat", json=ASK).json()["message"]["declined"] is False


def test_a_trial_that_goes_wrong_leaves_the_agent_ready(owner, worker, service, models_differ):  # noqa: F811
    c, url = owner

    def used_up(_m, _model):  # noqa: ANN001, ANN202
        raise LLMUnavailableError("tokens per day (TPD)")

    models_differ.routes.insert(0, ("## Output contract", used_up))
    c.post(f"{url}/trials", json={"model": "big-model"})
    drain(worker)
    assert c.get(f"{url}/trials").json()["trials"][0]["result"] == {"code": "allowance_used_up"}
    models_differ.routes.pop(0)
    c.post(f"{url}/trials", json={"model": "big-model"})
    assert c.post(f"{url}/stop").json()["stage"] == "ready"
    assert c.get(f"{url}/trials").json()["trials"][0]["status"] == "stopped"
    c.post(f"{url}/trials", json={"model": "big-model"})
    c.delete("/api/v1/keys/groq")
    drain(worker)
    assert c.get(f"{url}/trials").json()["trials"][0]["result"] == {"code": "key_missing"}
    assert c.get(url).json()["stage"] == "ready" and service.db.active_job(url.rsplit("/", 1)[-1]) is None


def test_a_retest_takes_the_place_of_a_waiting_trial_but_not_of_a_running_one(owner, worker, service, models_differ):  # noqa: F811
    c, url = owner
    aid = url.rsplit("/", 1)[-1]
    c.put(f"{url}/model", json={"model": "big-model"})
    c.post(f"{url}/trials", json={"model": "small-model"})
    job = service.db.claim_job("w", ("trial",))
    assert _code(c.post(f"{url}/resume")) == (409, "busy")
    service.db._run("UPDATE jobs SET status='queued', worker=NULL WHERE id=?", job["id"])
    assert c.post(f"{url}/resume").json()["stage"] != "ready"
    assert [t["status"] for t in service.db.trials(aid)] == ["stopped"]


def test_a_switch_can_be_taken_back(owner):  # noqa: F811
    c, url = owner
    assert c.put(f"{url}/model", json={"model": "big-model"}).json()["needs_retest"] is True
    for usual in ("", None):
        back = c.put(f"{url}/model", json={"model": usual}).json()
        assert back["needs_retest"] is False and back["model"] is None
    assert _code(c.post(f"{url}/trials", json={"model": ""})) == (422, "invalid_input")


def test_only_models_the_key_can_use(owner):  # noqa: F811
    c, url = owner
    assert c.get("/api/v1/keys/groq/models").json() == ["big-model", "small-model"]
    assert _code(c.get("/api/v1/keys/openai/models")) == (404, "not_found")
    assert _code(c.post(f"{url}/trials", json={"model": "imaginary"})) == (422, "unknown_model")
    assert _code(c.put(f"{url}/model", json={"model": "../../etc"})) == (422, "invalid_input")


def test_another_provider_forgets_the_model(owner):  # noqa: F811
    c, url = owner
    c.put(f"{url}/model", json={"model": "big-model"})
    c.put("/api/v1/keys/gemini", json={"key": "gemini_secret_value"})
    assert c.put(f"{url}/pay-with", json={"pay_with": "gemini"}).json()["model"] is None


def test_a_refused_trial_costs_no_old_result(owner, worker, service, models_differ):  # noqa: F811
    c, url = owner
    aid = url.rsplit("/", 1)[-1]
    old = [service.db.add_trial(aid, 1, "small-model")["id"] for _ in range(trials.MAX_KEPT - 1)]
    assert c.post(f"{url}/trials", json={"model": "small-model"}).status_code == 201
    assert _code(c.post(f"{url}/trials", json={"model": "big-model"})) == (409, "busy")
    kept = [t["id"] for t in service.db.trials(aid)]
    assert len(kept) == trials.MAX_KEPT and set(old) <= set(kept)
    drain(worker)
    assert c.post(f"{url}/trials", json={"model": "big-model"}).status_code == 201
    assert min(old) not in [t["id"] for t in service.db.trials(aid)]


def test_an_unexpected_error_ends_the_trial(owner, worker, service, models_differ, monkeypatch):  # noqa: F811
    c, url = owner
    aid = url.rsplit("/", 1)[-1]

    def broken(*_a) -> None:  # noqa: ANN002
        raise KeyError("strange")

    monkeypatch.setattr(trials, "_summary", broken)
    trial = c.post(f"{url}/trials", json={"model": "big-model"}).json()
    drain(worker)
    saved = service.db.trial(trial["id"])
    assert (saved["status"], saved["result"]) == ("failed", {"code": "internal_error"})
    last = [e["data"] for e in service.store.next_events(aid, 0, 10_000) if (e.get("data") or {}).get("type") == "trial"][-1]
    assert last["status"] == "failed" and c.get(url).json()["stage"] == "ready"


def test_a_refused_key_is_named_as_the_reason(owner, worker, service, models_differ):  # noqa: F811
    c, url = owner

    def refused(_m, _model):  # noqa: ANN001, ANN202
        raise LLMUnavailableError("Groq rejected the API key (401): nope")

    models_differ.routes.insert(0, ("## Output contract", refused))
    c.post(f"{url}/trials", json={"model": "big-model"})
    drain(worker)
    assert c.get(f"{url}/trials").json()["trials"][0]["result"] == {"code": "key_refused"}
    assert c.get("/api/v1/me").json()["keys"][0]["status"] == "refused" and c.get(url).json()["stage"] == "ready"
