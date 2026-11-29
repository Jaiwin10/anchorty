from __future__ import annotations

import httpx
import pytest
from pydantic import BaseModel

from anchorty.llm import (
    BudgetExceededError,
    ChatMessage,
    LLMAuthError,
    LLMUnavailableError,
    RunContext,
    StructuredOutputError,
    run_scope,
)
from anchorty.llm.client import LLMClient
from anchorty.llm.fake import FakeProvider
from anchorty.llm.groq import GroqProvider
from anchorty.llm.ollama import OllamaProvider
from anchorty.llm.ratelimit import RateLimiter, parse_duration


class Out(BaseModel):
    value: int


def _client(settings, store, providers, routes):
    return LLMClient(settings=settings, store=store, providers=providers, role_models=routes)


def test_structured_retries_with_feedback(settings, store):
    replies = iter(["not json", '{"value": "abc"}', '{"value": 7}'])
    fp = FakeProvider(default=lambda m, model: next(replies))
    c = _client(settings, store, {"fake": fp}, {"generator": [("fake", "m")]})
    out, _ = c.structured([ChatMessage(role="user", content="give json")], Out, "generator", retries=2)
    assert out.value == 7
    assert "not valid" in fp.calls[-1]["prompt"]  # validation error fed back to the model


def test_structured_gives_up(settings, store):
    fp = FakeProvider(default="nope")
    c = _client(settings, store, {"fake": fp}, {"generator": [("fake", "m")]})
    with pytest.raises(StructuredOutputError):
        c.structured([ChatMessage(role="user", content="x")], Out, "generator", retries=1)


class Down:
    name = "down"

    def chat(self, *a, **k):
        raise LLMUnavailableError("connection refused")

    def health(self):
        raise NotImplementedError


def test_fallback_to_second_provider_is_recorded(settings, store):
    c = _client(settings, store, {"down": Down(), "fake": FakeProvider(default='{"value": 1}')}, {"agent": [("down", "a"), ("fake", "b")]})
    ctx = RunContext(run_id="run-x")
    with run_scope(ctx):
        r = c.chat([ChatMessage(role="user", content="hi")], "agent")
    assert r.fallback and r.provider == "fake" and ctx.fallback_used
    rows = store.recent_llm_calls()
    assert any(x["ok"] == 0 and x["provider"] == "down" for x in rows) and any(x["fallback"] == 1 for x in rows)


def test_all_providers_down(settings, store):
    c = _client(settings, store, {"down": Down()}, {"agent": [("down", "a")]})
    with pytest.raises(LLMUnavailableError, match="All providers failed"):
        c.chat([ChatMessage(role="user", content="hi")], "agent")


def test_budget_and_cache(settings, store):
    s = settings.model_copy(update={"llm_cache": True})
    fp = FakeProvider(default="hello world")
    c = _client(s, store, {"fake": fp}, {"agent": [("fake", "m")]})
    ctx = RunContext(run_id="r", token_budget=10_000)
    with run_scope(ctx):
        c.chat([ChatMessage(role="user", content="same")], "agent")
        r2 = c.chat([ChatMessage(role="user", content="same")], "agent")
        assert r2.cached and len(fp.calls) == 1 and ctx.cached_calls == 1
    tight = RunContext(run_id="r2", token_budget=1)
    tight.tokens_used = 5
    with run_scope(tight), pytest.raises(BudgetExceededError):
        c.chat([ChatMessage(role="user", content="other")], "agent")


def test_groq_429_retry_after_then_success():
    calls = {"n": 0}
    slept: list[float] = []
    now = [0.0]

    def fake_sleep(s: float) -> None:
        slept.append(s)
        now[0] += s

    def handler(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"retry-after": "2"}, text="rate limited")
        return httpx.Response(200, headers={"x-ratelimit-remaining-tokens": "7000", "x-ratelimit-reset-tokens": "7.6s"},
                              json={"choices": [{"message": {"content": '{"ok": true}'}}], "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}})

    p = GroqProvider("k", "https://api.groq.test/openai/v1", rpm=30, tpm=8000, transport=httpx.MockTransport(handler), sleep=fake_sleep, clock=lambda: now[0])
    r = p.chat([ChatMessage(role="user", content="hi json")], "openai/gpt-oss-20b", 0.0, 100, True)
    assert r.text == '{"ok": true}' and r.prompt_tokens == 10 and calls["n"] == 2
    assert slept and abs(sum(slept) - 2.0) < 0.01


def test_groq_errors_never_carry_the_account_org_id():
    from anchorty.llm import LLMError

    body = ('{"error":{"message":"Rate limit reached for model `openai/gpt-oss-120b` in organization `org_01abcDEF9` service tier '
            '`on_demand` on tokens per day (TPD): Limit 200000. Please try again in 9m0s."}}')

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"retry-after": "540"}, text=body)

    p = GroqProvider("k", "https://api.groq.test/openai/v1", rpm=30, tpm=8000, transport=httpx.MockTransport(handler),
                     sleep=lambda s: None, clock=lambda: 0.0)
    with pytest.raises(LLMError) as exc:
        p.chat([ChatMessage(role="user", content="hi")], "openai/gpt-oss-120b", 0.0, 100, False)
    assert "org_01abcDEF9" not in str(exc.value) and "tokens per day" in str(exc.value)


def test_groq_drops_unsupported_param_and_auth_errors():
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = req.read().decode()
        seen.append(body)
        if "reasoning_effort" in body:
            return httpx.Response(400, text='{"error": "reasoning_effort is not supported for this model"}')
        return httpx.Response(200, json={"choices": [{"message": {"content": "x"}}], "usage": {}})

    p = GroqProvider("k", "https://g.test/v1", 30, 8000, transport=httpx.MockTransport(handler), sleep=lambda s: None)
    assert p.chat([ChatMessage(role="user", content="q")], "qwen/qwen3.8-27b", 0, 50, False).text == "x"
    assert len(seen) == 2
    with pytest.raises(LLMAuthError):
        GroqProvider(None, "https://g.test/v1", 30, 8000).chat([ChatMessage(role="user", content="q")], "m", 0, 5, False)
    deny = GroqProvider("bad", "https://g.test/v1", 30, 8000, transport=httpx.MockTransport(lambda r: httpx.Response(401, text="invalid key")))
    with pytest.raises(LLMAuthError):
        deny.chat([ChatMessage(role="user", content="q")], "m", 0, 5, False)


def test_ollama_errors_are_actionable():
    p = OllamaProvider("http://ollama.test", transport=httpx.MockTransport(lambda r: httpx.Response(404, text="model not found")))
    with pytest.raises(LLMUnavailableError, match="ollama pull"):
        p.chat([ChatMessage(role="user", content="q")], "qwen3:8b", 0, 10, False)

    def boom(r):
        raise httpx.ConnectError("refused")

    with pytest.raises(LLMUnavailableError, match="not reachable"):
        OllamaProvider("http://ollama.test", transport=httpx.MockTransport(boom)).chat([ChatMessage(role="user", content="q")], "m", 0, 10, False)
    ok = OllamaProvider("http://o.test", transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"message": {"content": "<think>x</think>{\"a\":1}"}, "prompt_eval_count": 3, "eval_count": 2})))
    assert ok.chat([ChatMessage(role="user", content="q")], "m", 0, 10, True).text == '{"a":1}'


def test_parse_duration_and_limiter():
    assert parse_duration("2m59.56s") == pytest.approx(179.56)
    assert parse_duration("7.66s") == pytest.approx(7.66)
    assert parse_duration("120ms") == pytest.approx(0.12)
    assert parse_duration("3") == 3.0
    now = [0.0]
    waits: list[float] = []

    def sleep(s):
        waits.append(s)
        now[0] += s

    lim = RateLimiter(rpm=2, tpm=1000, clock=lambda: now[0], sleep=sleep)
    lim.acquire(100)
    lim.acquire(100)
    lim.acquire(100)  # third request in the same minute must wait for the window
    assert sum(waits) >= 59
    lim2 = RateLimiter(rpm=100, tpm=500, clock=lambda: now[0], sleep=sleep)
    lim2.acquire(400)
    before = sum(waits)
    lim2.acquire(400)  # would exceed TPM -> waits
    assert sum(waits) > before
