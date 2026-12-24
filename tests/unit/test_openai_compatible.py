from __future__ import annotations

import json

import httpx
import pytest

from anchorty.llm import RunCancelledError, RunContext, run_scope
from anchorty.llm.base import ChatMessage, LLMAuthError
from anchorty.llm.client import LLMClient
from anchorty.llm.fake import FakeProvider
from anchorty.llm.groq import OpenAIProvider, OpenRouterProvider

ASK = [ChatMessage(role="user", content="hi")]
OK = {"choices": [{"message": {"content": "yo"}}], "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5}}


def _provider(cls, *replies):  # noqa: ANN001, ANN002, ANN202
    sent, queue = [], list(replies)

    def handler(req: httpx.Request) -> httpx.Response:
        sent.append(json.loads(req.content))
        status, body = queue.pop(0)
        return httpx.Response(status, json=body)

    return cls("k", "https://x.test/v1", 100, 10**6, transport=httpx.MockTransport(handler), sleep=lambda _s: None), sent


def test_openai_uses_its_own_token_limit_name_and_drops_a_refused_temperature():
    p, sent = _provider(OpenAIProvider, (400, {"error": {"message": "Unsupported value: 'temperature'"}}), (200, OK), (200, OK))
    assert p.chat(ASK, "gpt-5-mini", 0.0, 50, False).provider == "openai"
    p.chat(ASK, "gpt-5-mini", 0.0, 50, False)
    assert sent[0]["max_completion_tokens"] == 50 and "max_tokens" not in sent[0]
    assert ["temperature" in s for s in sent] == [True, False, False]


def test_errors_name_the_right_provider():
    p, _ = _provider(OpenRouterProvider, (401, {"error": "no"}))
    with pytest.raises(LLMAuthError, match="OpenRouter rejected"):
        p.chat(ASK, "m", 0.0, 5, False)


def test_cached_answers_stay_with_their_agent_and_go_with_it(settings, store):
    s = settings.model_copy(update={"llm_cache": True})
    fake = FakeProvider(default="x")
    a, b = (LLMClient(settings=s, store=store, providers={"f": fake}, role_models={"agent": [("f", "m")]}, cache_scope=x) for x in ("agent-a", "agent-ab"))
    a.chat(ASK, "agent")
    assert a.chat(ASK, "agent").cached and not b.chat(ASK, "agent").cached
    assert store.cache_delete_scope("agent-a") == 1
    assert not a.chat(ASK, "agent").cached and b.chat(ASK, "agent").cached


def test_a_stopped_run_makes_no_more_calls(settings, store):
    fake = FakeProvider(default="x")
    client = LLMClient(settings=settings, store=store, providers={"f": fake}, role_models={"agent": [("f", "m")]})
    with run_scope(RunContext(should_stop=lambda: True)), pytest.raises(RunCancelledError):
        client.chat(ASK, "agent")
    assert fake.calls == []
