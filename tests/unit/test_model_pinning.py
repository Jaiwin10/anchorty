"""Scores are only comparable when one model answered every question, so a scored pass never swaps models."""

from __future__ import annotations

import pytest

from anchorty.llm.base import ChatMessage, LLMRequestError, LLMUnavailableError
from anchorty.llm.client import LLMClient
from anchorty.llm.context import RunContext, run_scope
from anchorty.llm.fake import FakeProvider

ASK = [ChatMessage(role="user", content="q")]


def _down(_m, _model):  # noqa: ANN001, ANN202
    raise LLMUnavailableError("quota gone")


@pytest.fixture
def client(settings, store):
    providers = {"a": FakeProvider(default="from a"), "b": FakeProvider(default="from b")}
    return LLMClient(settings=settings, store=store, providers=providers, role_models={r: [("a", "m1"), ("b", "m2")] for r in ("agent", "judge")})


def test_pinned_role_stops_instead_of_swapping_models(client):
    ctx = RunContext(pin_roles={"agent"})
    with run_scope(ctx):
        assert client.chat(ASK, "agent").text == "from a"
        assert ctx.pins == {"agent": ("a", "m1")}
        client.provider("a").default = _down
        with pytest.raises(LLMUnavailableError):
            client.chat(ASK, "agent")
        assert client.chat(ASK, "judge").text == "from b"  # not pinned: falls back as before


def test_run_that_starts_on_the_fallback_stays_there(client):
    client.provider("a").default = _down
    with run_scope(RunContext(pin_roles={"agent"})) as ctx:
        assert client.chat(ASK, "agent").text == "from b"
        client.provider("a").default = "from a"
        resp = client.chat(ASK, "agent")
        assert resp.text == "from b" and resp.fallback and ctx.pins["agent"] == ("b", "m2")


def test_losing_the_race_for_the_pin_reasks_the_winner(client):
    ctx = RunContext(pin_roles={"agent"})

    def slow(_m, _model):  # noqa: ANN001, ANN202
        ctx.claim_pin("agent", "b", "m2")  # a parallel call was answered by b while a was still thinking
        return "from a"

    client.provider("a").default = slow
    with run_scope(ctx):
        assert client.chat(ASK, "agent").text == "from b"


def test_refused_request_is_not_reported_as_an_outage(client):
    def refuse(_m, _model):  # noqa: ANN001, ANN202
        raise LLMRequestError("bad request")

    client.provider("a").default = refuse
    with run_scope(RunContext(pin_roles={"agent"}, pins={"agent": ("a", "m1")})), pytest.raises(LLMRequestError):
        client.chat(ASK, "agent")
