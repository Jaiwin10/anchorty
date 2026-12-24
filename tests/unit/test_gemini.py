"""Gemini adapter: message mapping, hidden reasoning, and errors sorted into the right kind."""

from __future__ import annotations

import json

import httpx
import pytest

from anchorty.llm.base import ChatMessage, LLMAuthError, LLMRateLimitedError, LLMRequestError
from anchorty.llm.client import LLMClient
from anchorty.llm.gemini import GeminiProvider

MSGS = [ChatMessage(role="system", content="sys"), ChatMessage(role="user", content="hi"), ChatMessage(role="assistant", content="yo")]
OK = {"candidates": [{"content": {"parts": [{"text": "secret", "thought": True}, {"text": '{"a": 1}'}]}}],
      "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5, "thoughtsTokenCount": 7}}


def _provider(*replies: tuple[int, dict]):  # noqa: ANN202
    sent, waits, queue = [], [], list(replies)

    def handler(req: httpx.Request) -> httpx.Response:
        sent.append(json.loads(req.content))
        status, body = queue.pop(0)
        return httpx.Response(status, json=body)

    now = [0.0]

    def sleep(s: float) -> None:
        waits.append(s)
        now[0] += s

    return GeminiProvider("k", 100, 10**6, transport=httpx.MockTransport(handler), sleep=sleep, clock=lambda: now[0]), sent, waits


def _err(message: str, **details) -> dict:  # noqa: ANN003
    return {"error": {"message": message, "details": [details] if details else []}}


def test_maps_roles_and_hides_reasoning():
    p, sent, _ = _provider((200, OK))
    r = p.chat(MSGS, "gemini-x", 0.0, 100, True)
    assert r.text == '{"a": 1}' and r.total_tokens == 22
    assert sent[0]["systemInstruction"]["parts"][0]["text"] == "sys" and [c["role"] for c in sent[0]["contents"]] == ["user", "model"]
    assert sent[0]["generationConfig"]["responseMimeType"] == "application/json"


def test_drops_a_thinking_level_the_model_does_not_know():
    p, sent, _ = _provider((400, _err("Thinking level LOW is not supported")), (200, OK), (200, OK))
    p.chat(MSGS, "gemini-x", 0.0, 100, False)
    p.chat(MSGS, "gemini-x", 0.0, 100, False)
    assert ["thinkingConfig" in s["generationConfig"] for s in sent] == [True, False, False]


def test_waits_as_told_and_retries_overload():
    p, _, waits = _provider((429, _err("slow down", retryDelay="7s")), (503, _err("busy")), (200, OK))
    assert p.chat(MSGS, "g", 0.0, 10, False).text
    assert sum(waits) >= 7


@pytest.mark.parametrize(("status", "body", "error"), [
    (400, _err("API key not valid"), LLMAuthError),
    (400, _err("contents too long"), LLMRequestError),
    (429, _err("quota", quotaId="GenerateRequestsPerDayPerProject"), LLMRateLimitedError),
    (200, {"promptFeedback": {"blockReason": "SAFETY"}}, LLMRequestError),
])
def test_errors_keep_their_kind(status, body, error):
    p, _, _ = _provider((status, body))
    with pytest.raises(error):
        p.chat(MSGS, "g", 0.0, 10, False)


def test_routes_every_role_to_gemini(settings, store):
    client = LLMClient(settings=settings.model_copy(update={"llm_provider": "gemini", "fallback_provider": "none"}), store=store)
    routes = client.describe_routes()
    assert routes["agent"] == ["gemini:gemini-3.5-flash-lite"] and routes["judge"] == ["gemini:gemini-3.8-flash"]


def test_hidden_reasoning_is_reserved_in_the_rate_limit():
    p, sent, _ = _provider((200, OK))
    reserved = []
    limiter = p._limiter("g")
    acquire = limiter.acquire
    limiter.acquire = lambda n: (reserved.append(n), acquire(n))[1]
    p.chat(MSGS, "g", 0.0, 100, False)
    assert reserved[0] >= sent[0]["generationConfig"]["maxOutputTokens"]
