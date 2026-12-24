"""Provider-neutral LLM types and errors."""

from __future__ import annotations

from typing import Literal, Protocol

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class LLMResponse(BaseModel):
    text: str
    provider: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0
    cached: bool = False
    fallback: bool = False

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


class ProviderHealth(BaseModel):
    provider: str
    reachable: bool
    detail: str = ""
    models: list[str] = Field(default_factory=list)


class LLMError(RuntimeError):
    """Base class for all LLM failures."""


class LLMUnavailableError(LLMError):
    """Provider unreachable, timing out, or returning server errors after retries."""


class LLMRateLimitedError(LLMError):
    """Rate limit that cannot be waited out within a reasonable time (e.g. daily quota)."""


class LLMRequestError(LLMError):
    """The provider answered but refuses this particular request (HTTP 400). Other requests may still work."""


class LLMAuthError(LLMError):
    """Missing or rejected credentials."""


class BudgetExceededError(LLMError):
    """The run's token budget is exhausted."""


class RunCancelledError(BudgetExceededError):
    """Someone stopped this run. Handled like a spent budget: no more calls, everything finished is kept."""


class StructuredOutputError(LLMError):
    """The model did not return JSON matching the expected schema after retries."""


class LLMProvider(Protocol):
    name: str

    def chat(
        self,
        messages: list[ChatMessage],
        model: str,
        temperature: float,
        max_tokens: int,
        json_mode: bool,
    ) -> LLMResponse: ...

    def health(self) -> ProviderHealth: ...
