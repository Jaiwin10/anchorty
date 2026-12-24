"""Ruling on a conflict during a build and after it."""

from __future__ import annotations

import pytest

from anchorty.pipeline import BuildOptions, Factory, FactoryError
from anchorty.utils.jsonx import read_json

BRIEF = "I need an assistant that answers HR policy questions for shore staff."
OPTS = BuildOptions(tournament=False)


@pytest.fixture
def factory(settings, store, sim_client) -> Factory:
    return Factory(settings=settings, store=store, client=sim_client)


def _policy_side(conflict: dict) -> str:
    return next(s["claim_id"] for s in conflict["statements"] if s["source"] == "leave_policy.txt")


def test_ruling_after_a_finished_build_is_retested_on_resume(hr_docs, factory, sim_client):
    res = factory.forge(BRIEF, hr_docs, OPTS)
    [conflict] = [c for c in factory.conflicts(res.agent_id) if c["subject"].lower() == "annual leave"]
    assert conflict["ruling"] is None and conflict["applied"] is False
    assert any(e["level"] == "attention" for e in factory.store.list_events(agent_id=res.agent_id))
    ws = factory.workspace(res.agent_id)
    before = read_json(ws.artifact("eval_set.json"))

    factory.rule(res.agent_id, conflict["key"], "source", _policy_side(conflict))
    assert next(c for c in factory.conflicts(res.agent_id) if c["key"] == conflict["key"])["applied"] is False
    fake = sim_client.provider("fake")
    calls = len(fake.calls)
    assert factory.resume(res.agent_id).status == "succeeded"

    prompts = [c["prompt"] for c in fake.calls[calls:]]
    assert not any("Extract atomic factual claims" in p or "writing test questions" in p for p in prompts)
    after = read_json(ws.artifact("eval_set.json"))
    assert after["frozen_hash"] != before["frozen_hash"]
    ruled = [c for c in after["cases"] if c["subtype"] == "conflict" and c["verification"]["conflict_key"] == conflict["key"]]
    assert ruled[0]["expected_sources"] == ["leave_policy.txt"]
    definition = read_json(ws.artifact("agent_definition.json"))
    assert "24 days" in definition["owner_rulings"][0]
    assert next(c for c in factory.conflicts(res.agent_id) if c["key"] == conflict["key"])["applied"] is True


def test_ruling_made_while_tests_are_being_written_is_used_in_that_build(hr_docs, factory, sim_client):
    fake = sim_client.provider("fake")
    refusals = dict(fake.routes)["MUST REFUSE"]
    seen = {}

    def owner_rules_now(m, model):  # noqa: ANN001, ANN202
        agent = factory.store.list_agents()[0]["id"]
        conflict = factory.conflicts(agent)[0]
        factory.rule(agent, conflict["key"], "source", _policy_side(conflict))
        seen["key"] = conflict["key"]
        return refusals(m, model)

    fake.routes.insert(0, ("MUST REFUSE", owner_rules_now))
    res = factory.forge(BRIEF, hr_docs, OPTS)
    assert next(c for c in factory.conflicts(res.agent_id) if c["key"] == seen["key"])["applied"] is True


def test_unknown_conflict_is_refused(hr_docs, factory):
    res = factory.forge(BRIEF, hr_docs, OPTS)
    with pytest.raises(FactoryError, match="no conflict"):
        factory.rule(res.agent_id, "nope", "both")
