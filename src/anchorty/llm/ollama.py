"""Ollama provider (local open-weight models)."""

from __future__ import annotations

import time

import httpx

from anchorty.llm.base import ChatMessage, LLMResponse, LLMUnavailableError, ProviderHealth
from anchorty.utils.jsonx import strip_reasoning


class OllamaProvider:
    name = "ollama"

    def __init__(self, base_url: str, timeout_s: float = 600.0, transport: httpx.BaseTransport | None = None):
        self._base_url = base_url.rstrip("/")
        # local CPU inference can be slow: generous read timeout, short connect timeout
        self._http = httpx.Client(timeout=httpx.Timeout(timeout_s, connect=5.0), transport=transport)

    def chat(self, messages: list[ChatMessage], model: str, temperature: float, max_tokens: int, json_mode: bool) -> LLMResponse:
        payload: dict = {
            "model": model,
            "messages": [m.model_dump() for m in messages],
            "stream": False,
            "think": False,
            "options": {"temperature": temperature, "num_predict": max_tokens, "num_ctx": 8192},
        }
        if json_mode:
            payload["format"] = "json"
        t0 = time.perf_counter()
        try:
            resp = self._http.post(f"{self._base_url}/api/chat", json=payload)
        except httpx.ConnectError as exc:
            raise LLMUnavailableError(
                f"Ollama is not reachable at {self._base_url}. Start it with `ollama serve` (local) - "
                "it is not available on hosted deployments."
            ) from exc
        except httpx.HTTPError as exc:
            raise LLMUnavailableError(f"Ollama request failed: {exc}") from exc
        if resp.status_code == 404:
            raise LLMUnavailableError(f"Ollama model '{model}' is not installed. Run `ollama pull {model}`.")
        if resp.status_code == 400 and "think" in resp.text:
            payload.pop("think", None)
            resp = self._http.post(f"{self._base_url}/api/chat", json=payload)
        if resp.status_code != 200:
            raise LLMUnavailableError(f"Ollama error {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        return LLMResponse(
            text=strip_reasoning(data.get("message", {}).get("content", "")),
            provider=self.name,
            model=model,
            prompt_tokens=int(data.get("prompt_eval_count") or 0),
            completion_tokens=int(data.get("eval_count") or 0),
            latency_ms=int((time.perf_counter() - t0) * 1000),
        )

    def health(self) -> ProviderHealth:
        try:
            resp = self._http.get(f"{self._base_url}/api/tags", timeout=5)
        except httpx.HTTPError as exc:
            return ProviderHealth(provider=self.name, reachable=False, detail=f"not reachable at {self._base_url} ({type(exc).__name__})")
        if resp.status_code != 200:
            return ProviderHealth(provider=self.name, reachable=False, detail=f"HTTP {resp.status_code}")
        models = sorted(m["name"] for m in resp.json().get("models", []))
        return ProviderHealth(provider=self.name, reachable=True, detail=f"{len(models)} local models", models=models)
