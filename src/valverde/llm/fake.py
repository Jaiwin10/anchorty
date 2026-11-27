"""Deterministic scripted provider for automated tests (no network, no model)."""

from __future__ import annotations

from collections.abc import Callable

from valverde.llm.base import ChatMessage, LLMResponse, ProviderHealth

Handler = Callable[[list[ChatMessage], str], str]


class FakeProvider:
    """Routes each request to the first handler whose trigger string appears in the prompt."""

    name = "fake"

    def __init__(self, routes: list[tuple[str, Handler | str]] | None = None, default: Handler | str | None = None):
        self.routes = routes or []
        self.default = default
        self.calls: list[dict] = []

    def add(self, trigger: str, handler: Handler | str) -> None:
        self.routes.append((trigger, handler))

    def chat(self, messages: list[ChatMessage], model: str, temperature: float, max_tokens: int, json_mode: bool) -> LLMResponse:
        blob = "\n".join(m.content for m in messages)
        self.calls.append({"model": model, "prompt": blob, "json_mode": json_mode})
        handler: Handler | str | None = None
        for trigger, h in self.routes:
            if trigger in blob:
                handler = h
                break
        if handler is None:
            handler = self.default
        if handler is None:
            raise AssertionError(f"FakeProvider has no route for prompt: {blob[:300]}")
        text = handler(messages, model) if callable(handler) else handler
        return LLMResponse(
            text=text,
            provider=self.name,
            model=model,
            prompt_tokens=len(blob) // 4,
            completion_tokens=len(text) // 4,
            latency_ms=1,
        )

    def health(self) -> ProviderHealth:
        return ProviderHealth(provider=self.name, reachable=True, detail="scripted test provider", models=["fake-model"])
