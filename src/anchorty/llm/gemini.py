"""Google Gemini provider (generateContent over HTTPS). Serves both Gemini and Gemma models with one key."""

from __future__ import annotations

import threading
import time

import httpx

from anchorty.llm.base import (
    ChatMessage,
    LLMAuthError,
    LLMRateLimitedError,
    LLMRequestError,
    LLMResponse,
    LLMUnavailableError,
    ProviderHealth,
)
from anchorty.llm.ratelimit import RateLimiter, parse_duration
from anchorty.utils.logging import get_logger

log = get_logger("llm.gemini")

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
MAX_WAITABLE_RETRY_S = 90.0
MAX_ATTEMPTS = 6
MAX_NO_REPLY = 3  # an overloaded model often never answers; give up on it in minutes, since builds can resume
THINKING_ALLOWANCE = 1024  # hidden reasoning is billed against the output limit; without room for it answers get cut off


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str | None, rpm: int, tpm: int, timeout_s: float = 60.0, transport: httpx.BaseTransport | None = None,
                 sleep=time.sleep, clock=time.monotonic):  # noqa: ANN001
        self._api_key = api_key
        self._rpm, self._tpm = rpm, tpm
        self._sleep, self._clock = sleep, clock
        self._limiters: dict[str, RateLimiter] = {}
        self._lock = threading.Lock()
        self._no_thinking_level: set[str] = set()
        self._http = httpx.Client(timeout=timeout_s, transport=transport)

    def _limiter(self, model: str) -> RateLimiter:
        with self._lock:
            return self._limiters.setdefault(model, RateLimiter(self._rpm, self._tpm, clock=self._clock, sleep=self._sleep))

    def _headers(self) -> dict[str, str]:
        if not self._api_key:
            raise LLMAuthError("GEMINI_API_KEY is not set.")
        return {"x-goog-api-key": self._api_key}

    @staticmethod
    def _payload(messages: list[ChatMessage], temperature: float, max_tokens: int, json_mode: bool) -> dict:
        config: dict = {"temperature": temperature, "maxOutputTokens": max_tokens + THINKING_ALLOWANCE}
        if json_mode:
            config["responseMimeType"] = "application/json"
        body: dict = {
            "contents": [{"role": "model" if m.role == "assistant" else "user", "parts": [{"text": m.content}]} for m in messages if m.role != "system"],
            "generationConfig": config,
        }
        if system := "\n\n".join(m.content for m in messages if m.role == "system"):
            body["systemInstruction"] = {"parts": [{"text": system}]}
        return body

    def chat(self, messages: list[ChatMessage], model: str, temperature: float, max_tokens: int, json_mode: bool) -> LLMResponse:
        headers = self._headers()
        body = self._payload(messages, temperature, max_tokens, json_mode)
        est = int(sum(len(m.content) for m in messages) / 3.5) + max_tokens + THINKING_ALLOWANCE
        limiter = self._limiter(model)
        backoff, no_reply = 2.0, 0
        for attempt in range(1, MAX_ATTEMPTS + 1):
            if model not in self._no_thinking_level:
                body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": "low"}
            else:
                body["generationConfig"].pop("thinkingConfig", None)
            limiter.acquire(est)
            t0 = time.perf_counter()
            try:
                resp = self._http.post(f"{BASE_URL}/models/{model}:generateContent", headers=headers, json=body)
            except httpx.HTTPError as exc:
                no_reply += 1
                log.info("Gemini gave no reply on %s (attempt %d): %s", model, attempt, exc)
                if no_reply >= MAX_NO_REPLY:
                    raise LLMUnavailableError(f"Gemini unreachable after {attempt} attempts: {exc}") from exc
                self._sleep(backoff)
                backoff *= 2
                continue
            if resp.status_code == 200:
                return self._read(resp.json(), model, limiter, est, int((time.perf_counter() - t0) * 1000))
            message, retry_after = self._error(resp)
            log.info("Gemini %d on %s (attempt %d): %s", resp.status_code, model, attempt, message[:160])
            if resp.status_code in (401, 403) or "API key" in message:
                raise LLMAuthError(f"Gemini rejected the API key ({resp.status_code}): {message}")
            if resp.status_code == 400:
                if "thinking" in message.lower() and model not in self._no_thinking_level:
                    self._no_thinking_level.add(model)
                    continue
                raise LLMRequestError(f"Gemini bad request for {model}: {message}")
            if resp.status_code == 404:
                raise LLMUnavailableError(f"Gemini model '{model}' not found or not enabled for this key: {message}")
            if resp.status_code == 429:
                wait = retry_after or backoff
                if wait > MAX_WAITABLE_RETRY_S or attempt == MAX_ATTEMPTS or "PerDay" in resp.text:
                    daily = " (tokens per day)" if "PerDay" in resp.text else ""
                    raise LLMRateLimitedError(f"Gemini rate limit for {model}{daily}: {message}")
                limiter.block_for(wait)
            elif attempt == MAX_ATTEMPTS:
                raise LLMUnavailableError(f"Gemini error {resp.status_code} after {attempt} attempts: {message}")
            else:
                self._sleep(backoff)
            backoff = min(backoff * 2, 30)
        raise LLMUnavailableError(f"Gemini gave no answer for {model} after {MAX_ATTEMPTS} attempts")

    def _read(self, data: dict, model: str, limiter: RateLimiter, est: int, latency_ms: int) -> LLMResponse:
        candidates = data.get("candidates") or []
        if not candidates:
            raise LLMRequestError(f"Gemini declined to answer: {(data.get('promptFeedback') or {}).get('blockReason', 'no candidates returned')}")
        parts = (candidates[0].get("content") or {}).get("parts") or []
        usage = data.get("usageMetadata") or {}
        prompt = int(usage.get("promptTokenCount") or 0)
        output = int(usage.get("candidatesTokenCount") or 0) + int(usage.get("thoughtsTokenCount") or 0)
        limiter.record_actual(est, prompt + output or est)
        return LLMResponse(text="".join(p.get("text", "") for p in parts if not p.get("thought")), provider=self.name, model=model,
                           prompt_tokens=prompt, completion_tokens=output, latency_ms=latency_ms)

    @staticmethod
    def _error(resp: httpx.Response) -> tuple[str, float | None]:
        try:
            err = resp.json()["error"]
            delay = next((parse_duration(d["retryDelay"]) for d in err.get("details", []) if "retryDelay" in d), None)
            return str(err.get("message", ""))[:400], delay
        except (ValueError, KeyError, TypeError):
            return resp.text[:400], None

    def health(self) -> ProviderHealth:
        try:
            resp = self._http.get(f"{BASE_URL}/models", params={"pageSize": 200}, headers=self._headers(), timeout=10)
        except (httpx.HTTPError, LLMAuthError) as exc:
            return ProviderHealth(provider=self.name, reachable=False, detail=str(exc))
        if resp.status_code != 200:
            return ProviderHealth(provider=self.name, reachable=False, detail=f"HTTP {resp.status_code}: {self._error(resp)[0][:200]}")
        models = sorted(m["name"].removeprefix("models/") for m in resp.json().get("models", []) if "generateContent" in m.get("supportedGenerationMethods", []))
        return ProviderHealth(provider=self.name, reachable=True, detail=f"{len(models)} models available", models=models)
