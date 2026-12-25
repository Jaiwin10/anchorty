"""Role-based LLM client: routing, fallback, caching, budgets, telemetry and structured output.

Roles decouple *what a call is for* from *which model serves it*:
  generator - intake, requirements, agent drafting, eval writing, optimisation edits
  agent     - the generated agent answering questions (runtime)
  judge     - scoring answers (deliberately a different model family from generator/agent)
"""

from __future__ import annotations

import hashlib
import json
import threading
from typing import Literal, TypeVar

from pydantic import BaseModel, ValidationError

from anchorty.config import Settings, get_settings
from anchorty.llm.base import (
    BudgetExceededError,
    ChatMessage,
    LLMAuthError,
    LLMError,
    LLMProvider,
    LLMRateLimitedError,
    LLMRequestError,
    LLMResponse,
    LLMUnavailableError,
    ProviderHealth,
    RunCancelledError,
    StructuredOutputError,
)
from anchorty.llm.context import current_run
from anchorty.persistence.store import Store, get_store
from anchorty.utils.jsonx import JsonExtractionError, extract_json
from anchorty.utils.logging import get_logger

log = get_logger("llm.client")

OPENAI_URL = "https://api.openai.com/v1"
OPENROUTER_URL = "https://openrouter.ai/api/v1"

Role = Literal["generator", "agent", "judge"]
T = TypeVar("T", bound=BaseModel)

_FALLBACK_ERRORS = (LLMUnavailableError, LLMRateLimitedError, LLMAuthError, LLMRequestError)


class LLMClient:
    def __init__(
        self,
        settings: Settings | None = None,
        store: Store | None = None,
        providers: dict[str, LLMProvider] | None = None,
        role_models: dict[str, list[tuple[str, str]]] | None = None,
        cache_scope: str = "",
    ):
        self.settings = settings or get_settings()
        self.store = store or get_store(self.settings.db_path)
        self._providers: dict[str, LLMProvider] = dict(providers or {})
        self._role_models = role_models
        self.cache_scope = cache_scope  # answers cached for one agent are never served to another, and go when it is deleted
        self._lock = threading.Lock()
        self._fallback_announced: set[str] = set()

    # ------------------------------------------------------------ providers
    def provider(self, name: str) -> LLMProvider:
        with self._lock:
            if name not in self._providers:
                if name == "groq":
                    from anchorty.llm.groq import GroqProvider

                    key = self.settings.groq_api_key.get_secret_value() if self.settings.groq_api_key else None
                    self._providers[name] = GroqProvider(
                        key, self.settings.groq_base_url, self.settings.groq_rpm, self.settings.groq_tpm,
                        timeout_s=self.settings.request_timeout_s,
                    )
                elif name == "gemini":
                    from anchorty.llm.gemini import GeminiProvider

                    key = self.settings.gemini_api_key.get_secret_value() if self.settings.gemini_api_key else None
                    self._providers[name] = GeminiProvider(key, self.settings.gemini_rpm, self.settings.gemini_tpm,
                                                           timeout_s=min(60.0, self.settings.request_timeout_s))
                elif name in ("openai", "openrouter"):
                    from anchorty.llm.groq import OpenAIProvider, OpenRouterProvider

                    s = self.settings
                    secret = s.openai_api_key if name == "openai" else s.openrouter_api_key
                    cls, url = (OpenAIProvider, OPENAI_URL) if name == "openai" else (OpenRouterProvider, OPENROUTER_URL)
                    self._providers[name] = cls(secret.get_secret_value() if secret else None, url, s.paid_rpm, s.paid_tpm, timeout_s=s.request_timeout_s)
                elif name == "ollama":
                    from anchorty.llm.ollama import OllamaProvider

                    self._providers[name] = OllamaProvider(self.settings.ollama_base_url)
                else:
                    raise LLMError(f"Unknown provider '{name}'")
            return self._providers[name]

    def route(self, role: Role) -> list[tuple[str, str]]:
        """Ordered (provider, model) candidates for a role: primary first, then fallback."""
        if self._role_models and role in self._role_models:
            return self._role_models[role]
        s = self.settings
        groq_model = {"generator": s.generator_model, "agent": s.agent_model, "judge": s.judge_model}[role]
        ollama_model = s.ollama_judge_model if role == "judge" else s.ollama_model
        gemini_model = s.gemini_judge_model if role == "judge" else s.gemini_model
        judge = role == "judge"
        primary = {"openai": ("openai", s.openai_judge_model if judge else s.openai_model),
                   "openrouter": ("openrouter", s.openrouter_judge_model if judge else s.openrouter_model),
                   "groq": ("groq", groq_model), "gemini": ("gemini", gemini_model), "ollama": ("ollama", ollama_model)}[s.llm_provider]
        if role == "agent" and s.agent_model_override:
            primary = (primary[0], s.agent_model_override)
        chain = [primary]
        if s.fallback_provider == "ollama" and primary[0] != "ollama":
            chain.append(("ollama", ollama_model))
        return chain

    def describe_routes(self) -> dict[str, list[str]]:
        return {role: [f"{p}:{m}" for p, m in self.route(role)] for role in ("generator", "agent", "judge")}

    def health(self) -> list[ProviderHealth]:
        names = []
        for role in ("generator", "agent", "judge"):
            for p, _ in self.route(role):
                if p not in names:
                    names.append(p)
        out = []
        for n in names:
            try:
                out.append(self.provider(n).health())
            except LLMError as exc:
                out.append(ProviderHealth(provider=n, reachable=False, detail=str(exc)))
        return out

    # ---------------------------------------------------------------- calls
    @staticmethod
    def _cache_key(provider: str, model: str, messages: list[ChatMessage], temperature: float, max_tokens: int, json_mode: bool, salt: str) -> str:
        blob = json.dumps(
            [provider, model, [m.model_dump() for m in messages], round(temperature, 3), max_tokens, json_mode, salt],
            sort_keys=True,
        )
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    def chat(
        self,
        messages: list[ChatMessage],
        role: Role,
        *,
        temperature: float = 0.0,
        max_tokens: int = 1500,
        json_mode: bool = False,
        use_cache: bool = True,
        cache_salt: str = "",
    ) -> LLMResponse:
        ctx = current_run()
        if ctx.should_stop is not None and ctx.should_stop():
            raise RunCancelledError("Stopped by the user")
        if ctx.token_budget is not None and ctx.tokens_used >= ctx.token_budget:
            raise BudgetExceededError(f"Run token budget of {ctx.token_budget:,} exhausted ({ctx.tokens_used:,} used)")

        errors: list[str] = []
        only_refusals = True
        route = self.route(role)
        pinned = ctx.pins.get(role) if role in ctx.pin_roles else None
        for pname, model in [pinned] if pinned else route:
            is_fallback = (pname, model) != route[0]
            key = self._cache_key(pname, model, messages, temperature, max_tokens, json_mode, cache_salt)
            if self.cache_scope:
                key = f"{self.cache_scope}:{key}"
            if use_cache and self.settings.llm_cache:
                hit = self.store.cache_get(key)
                if hit is not None:
                    if not ctx.claim_pin(role, pname, model):
                        break
                    resp = LLMResponse(**{**hit, "cached": True, "latency_ms": 0, "fallback": is_fallback})
                    ctx.add_usage(resp.total_tokens, cached=True)
                    self._record(ctx, role, resp, ok=True)
                    return resp
            try:
                provider = self.provider(pname)
                resp = provider.chat(messages, model, temperature, max_tokens, json_mode)
            except _FALLBACK_ERRORS as exc:
                errors.append(f"{pname}:{model} -> {exc}")
                only_refusals = only_refusals and isinstance(exc, LLMRequestError)
                self.store.record_llm_call(
                    run_id=ctx.run_id, role=role, stage=ctx.stage, provider=pname, model=model,
                    prompt_tokens=0, completion_tokens=0, latency_ms=0, cached=0, ok=0, fallback=int(is_fallback),
                    error=str(exc)[:500],
                )
                log.warning("LLM %s failed on %s:%s: %s", role, pname, model, exc)
                continue
            if not ctx.claim_pin(role, pname, model):
                ctx.add_usage(resp.total_tokens, cached=False)
                self._record(ctx, role, resp, ok=True)
                break
            resp.fallback = is_fallback
            if is_fallback:
                ctx.fallback_used = True
                if pname not in self._fallback_announced and ctx.run_id:
                    self._fallback_announced.add(pname)
                    self.store.add_event(
                        ctx.run_id, ctx.stage, f"Primary provider failed; using fallback {pname}:{model}",
                        level="warning", data={"errors": errors},
                    )
            ctx.add_usage(resp.total_tokens, cached=False)
            self._record(ctx, role, resp, ok=True)
            if use_cache and self.settings.llm_cache and resp.text.strip():
                self.store.cache_put(key, resp.model_dump(exclude={"cached", "fallback", "latency_ms"}))
            return resp
        else:
            exc_type = LLMRequestError if only_refusals else LLMUnavailableError
            raise exc_type("All providers failed for role '" + role + "': " + " | ".join(errors))
        # a parallel call pinned this role to another model first: ask that one, so the run keeps a single model
        return self.chat(messages, role, temperature=temperature, max_tokens=max_tokens, json_mode=json_mode,
                         use_cache=use_cache, cache_salt=cache_salt)

    def _record(self, ctx, role: str, resp: LLMResponse, ok: bool) -> None:  # noqa: ANN001
        self.store.record_llm_call(
            run_id=ctx.run_id, role=role, stage=ctx.stage, provider=resp.provider, model=resp.model,
            prompt_tokens=resp.prompt_tokens, completion_tokens=resp.completion_tokens, latency_ms=resp.latency_ms,
            cached=int(resp.cached), ok=int(ok), fallback=int(resp.fallback), error=None,
        )

    def structured(
        self,
        messages: list[ChatMessage],
        schema: type[T],
        role: Role,
        *,
        temperature: float = 0.0,
        max_tokens: int = 2000,
        retries: int = 2,
        cache_salt: str = "",
    ) -> tuple[T, LLMResponse]:
        """Call the model in JSON mode and validate against `schema`, feeding validation errors back on retry."""
        convo = list(messages)
        last_error = ""
        for attempt in range(retries + 1):
            resp = self.chat(
                convo, role, temperature=temperature, max_tokens=max_tokens, json_mode=True,
                use_cache=attempt == 0, cache_salt=cache_salt,
            )
            try:
                data = extract_json(resp.text)
                if isinstance(data, list) and "items" in schema.model_fields:
                    data = {"items": data}
                return schema.model_validate(data), resp
            except (JsonExtractionError, ValidationError) as exc:
                last_error = str(exc)[:1500]
                log.info("Structured output invalid for %s (attempt %d): %s", schema.__name__, attempt + 1, last_error[:200])
                convo = list(messages) + [
                    ChatMessage(role="assistant", content=resp.text[:4000]),
                    ChatMessage(
                        role="user",
                        content=(
                            "Your previous reply was not valid for the required JSON schema. Error:\n"
                            f"{last_error}\nReturn ONLY the corrected JSON object."
                        ),
                    ),
                ]
        raise StructuredOutputError(f"{schema.__name__}: model output failed validation after {retries + 1} attempts: {last_error}")


_CLIENT: LLMClient | None = None
_CLIENT_LOCK = threading.Lock()


def get_client() -> LLMClient:
    global _CLIENT
    with _CLIENT_LOCK:
        if _CLIENT is None or _CLIENT.settings is not get_settings():
            _CLIENT = LLMClient()
        return _CLIENT


def reset_client() -> None:
    global _CLIENT
    with _CLIENT_LOCK:
        _CLIENT = None
