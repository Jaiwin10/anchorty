"""Groq, OpenAI and OpenRouter: one adapter for providers that speak the OpenAI chat completions protocol."""

from __future__ import annotations

import re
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

log = get_logger("llm.groq")
_ORG_ID = re.compile(r"org_[A-Za-z0-9]+")

MAX_WAITABLE_RETRY_S = 90.0


def _reasoning_params(model: str) -> dict:
    """Keep hidden reasoning short: it costs tokens against a tight free-tier TPM."""
    if model.startswith("openai/gpt-oss"):
        return {"reasoning_effort": "low", "include_reasoning": False}
    if "qwen3" in model:
        return {"reasoning_effort": "none"}
    return {}


class GroqProvider:
    name = "groq"
    label = "Groq"
    token_param = "max_tokens"
    no_key = "GROQ_API_KEY is not set. Add it to .env (local) or the Streamlit secrets panel (hosted)."

    def __init__(
        self,
        api_key: str | None,
        base_url: str,
        rpm: int,
        tpm: int,
        timeout_s: float = 120.0,
        transport: httpx.BaseTransport | None = None,
        sleep=time.sleep,
        clock=time.monotonic,
    ):
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._rpm, self._tpm = rpm, tpm
        self._limiters: dict[str, RateLimiter] = {}
        self._unsupported_params: dict[str, set[str]] = {}
        self._sleep = sleep
        self._clock = clock
        self._http = httpx.Client(timeout=timeout_s, transport=transport)

    def _reasoning(self, model: str) -> dict:
        return _reasoning_params(model)

    def _limiter(self, model: str) -> RateLimiter:
        if model not in self._limiters:
            self._limiters[model] = RateLimiter(self._rpm, self._tpm, clock=self._clock, sleep=self._sleep)
        return self._limiters[model]

    def _headers(self) -> dict[str, str]:
        if not self._api_key:
            raise LLMAuthError(self.no_key)
        return {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}

    def chat(self, messages: list[ChatMessage], model: str, temperature: float, max_tokens: int, json_mode: bool) -> LLMResponse:
        headers = self._headers()
        payload: dict = {
            "model": model,
            "messages": [m.model_dump() for m in messages],
            "temperature": temperature,
            self.token_param: max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        for k, v in self._reasoning(model).items():
            if k not in self._unsupported_params.get(model, set()):
                payload[k] = v

        if "temperature" in self._unsupported_params.get(model, set()):
            payload.pop("temperature")

        est = int(sum(len(m.content) for m in messages) / 3.5) + max_tokens
        limiter = self._limiter(model)
        attempt, backoff = 0, 1.5
        while True:
            attempt += 1
            limiter.acquire(est)
            t0 = time.perf_counter()
            try:
                resp = self._http.post(f"{self._base_url}/chat/completions", headers=headers, json=payload)
            except httpx.HTTPError as exc:
                if attempt >= 4:
                    raise LLMUnavailableError(f"{self.label} unreachable after {attempt} attempts: {exc}") from exc
                log.warning("%s transport error (%s); retrying in %.1fs", self.label, exc, backoff)
                self._sleep(backoff)
                backoff *= 2
                continue
            latency_ms = int((time.perf_counter() - t0) * 1000)
            limiter.update_from_headers({k.lower(): v for k, v in resp.headers.items()})

            if resp.status_code == 200:
                data = resp.json()
                choice = data["choices"][0]["message"]
                usage = data.get("usage") or {}
                text = choice.get("content") or ""
                actual = int(usage.get("total_tokens") or est)
                limiter.record_actual(est, actual)
                return LLMResponse(
                    text=text,
                    provider=self.name,
                    model=model,
                    prompt_tokens=int(usage.get("prompt_tokens") or 0),
                    completion_tokens=int(usage.get("completion_tokens") or 0),
                    latency_ms=latency_ms,
                )
            body = _ORG_ID.sub("org_…", resp.text[:500])  # error text reaches logs, events and artifacts: no account ids
            if resp.status_code in (401, 403):
                raise LLMAuthError(f"{self.label} rejected the API key ({resp.status_code}): {body}")
            if resp.status_code == 400:
                dropped = [k for k in ("reasoning_effort", "include_reasoning", "temperature") if k in payload and k in body]
                if dropped:
                    self._unsupported_params.setdefault(model, set()).update(dropped)
                    for k in dropped:
                        payload.pop(k, None)
                    log.info("Model %s does not accept %s; retrying without", model, dropped)
                    continue
                if json_mode and "json" in body.lower() and attempt < 3:
                    # Groq returns 400 'json_validate_failed' when the model broke JSON mode; a retry usually fixes it
                    log.warning("%s JSON-mode validation failed; retrying (%s)", self.label, body[:120])
                    payload["temperature"] = min(1.0, temperature + 0.2)
                    continue
                raise LLMRequestError(f"{self.label} bad request for {model}: {body}")
            if resp.status_code == 404:
                raise LLMUnavailableError(f"{self.label} model '{model}' not found or not enabled for this key: {body}")
            if resp.status_code == 429:
                retry_after = parse_duration(resp.headers.get("retry-after")) or backoff
                if retry_after > MAX_WAITABLE_RETRY_S or attempt >= 6:
                    raise LLMRateLimitedError(
                        f"{self.label} rate limit for {model} (retry-after {retry_after:.0f}s, attempt {attempt}): {body}"
                    )
                log.info("%s 429 on %s; waiting %.1fs (attempt %d)", self.label, model, retry_after, attempt)
                limiter.block_for(retry_after)
                backoff = min(backoff * 2, 30)
                continue
            if resp.status_code >= 500:
                if attempt >= 4:
                    raise LLMUnavailableError(f"{self.label} server error {resp.status_code} after {attempt} attempts: {body}")
                self._sleep(backoff)
                backoff *= 2
                continue
            raise LLMUnavailableError(f"{self.label} unexpected status {resp.status_code}: {body}")

    def health(self) -> ProviderHealth:
        if not self._api_key:
            return ProviderHealth(provider=self.name, reachable=False, detail="API key not set")
        try:
            resp = self._http.get(f"{self._base_url}/models", headers=self._headers(), timeout=10)
        except httpx.HTTPError as exc:
            return ProviderHealth(provider=self.name, reachable=False, detail=f"unreachable: {exc}")
        if resp.status_code != 200:
            return ProviderHealth(provider=self.name, reachable=False, detail=f"HTTP {resp.status_code}: {resp.text[:200]}")
        models = sorted(m["id"] for m in resp.json().get("data", []) if m.get("active", True))
        return ProviderHealth(provider=self.name, reachable=True, detail=f"{len(models)} models available", models=models)


class OpenAIProvider(GroqProvider):
    name = "openai"
    label = "OpenAI"
    token_param = "max_completion_tokens"
    no_key = "OPENAI_API_KEY is not set."

    def _reasoning(self, model: str) -> dict:
        return {"reasoning_effort": "low"} if re.match(r"gpt-5|o\d", model) else {}


class OpenRouterProvider(GroqProvider):
    name = "openrouter"
    label = "OpenRouter"
    no_key = "OPENROUTER_API_KEY is not set."

    def _reasoning(self, model: str) -> dict:
        return {}

    def health(self) -> ProviderHealth:
        """OpenRouter lists its models to anyone, so ask about the key itself first."""
        try:
            resp = self._http.get(f"{self._base_url}/key", headers=self._headers(), timeout=10)
        except (httpx.HTTPError, LLMAuthError) as exc:
            return ProviderHealth(provider=self.name, reachable=False, detail=f"unreachable: {exc}")
        if resp.status_code != 200:
            return ProviderHealth(provider=self.name, reachable=False, detail=f"HTTP {resp.status_code}: {resp.text[:200]}")
        return super().health()
