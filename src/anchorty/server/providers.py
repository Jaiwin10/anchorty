"""Which key pays for which agent, and the AI client that comes with it.

An agent runs on its owner's key, or on the site's key if it was built from the free pool. The client is built from that
one key and never falls back to another, so nobody's agent can end up spending somebody else's allowance.
"""

from __future__ import annotations

import hashlib
import re
import threading
from collections import OrderedDict

from pydantic import SecretStr

from anchorty.config import Settings
from anchorty.llm.base import LLMProvider
from anchorty.llm.client import LLMClient
from anchorty.server.db import ServerDB

MAX_CLIENTS = 256
KEY_TROUBLE = re.compile(r"rejected the API key|API_KEY is not set", re.I)


class NoKeyError(RuntimeError):
    """The agent's owner has no usable key for its provider."""


class Clients:
    def __init__(self, base: Settings, db: ServerDB):
        self.base = base
        self.db = db
        self._adapters: OrderedDict[str, LLMProvider] = OrderedDict()  # one per key, so its rate limiter sees all of the key's calls
        self._lock = threading.Lock()

    def _site_provider(self) -> str:
        return self.base.llm_provider

    def pool_provider(self) -> str:
        return self._site_provider()

    def settings_for(self, provider: str, secret: str | None) -> Settings:
        update: dict = {"llm_provider": provider, "fallback_provider": "none"}
        if secret is not None:
            update |= {f"{p}_api_key": None for p in ("groq", "gemini", "openai", "openrouter")}
            update[f"{provider}_api_key"] = SecretStr(secret)
        return self.base.model_copy(update=update)

    def for_agent(self, agent: dict) -> tuple[Settings, LLMClient]:
        secret = None
        if agent["funding"] == "own":
            secret = self.db.key_secret(agent["user_id"], agent["provider"])
            if secret is None:
                raise NoKeyError(f"No {agent['provider']} key is saved for this account.")
        return self._client(agent["provider"], secret, agent["agent_id"], agent.get("model") or "")

    def _client(self, provider: str, secret: str | None, scope: str, model: str = "") -> tuple[Settings, LLMClient]:
        settings = self.settings_for(provider, secret).model_copy(update={"agent_model_override": model})
        key = f"{provider}:{hashlib.sha256((secret or 'site').encode()).hexdigest()}"
        client = LLMClient(settings=settings, store=self.db.store, cache_scope=scope)
        with self._lock:
            adapter = self._adapters.get(key)
            if adapter is None:
                adapter = self._adapters[key] = client.provider(provider)
                while len(self._adapters) > MAX_CLIENTS:
                    self._adapters.popitem(last=False)
            self._adapters.move_to_end(key)
            client._providers[provider] = adapter
        return settings, client

    def models(self, provider: str, secret: str) -> list[str]:
        return LLMClient(settings=self.settings_for(provider, secret), store=self.db.store).provider(provider).health().models

    def check(self, provider: str, secret: str) -> str:
        """'working', 'refused' or 'unreachable'. Asks the provider; spends no tokens."""
        health = LLMClient(settings=self.settings_for(provider, secret), store=self.db.store).provider(provider).health()
        if health.reachable:
            return "working"
        return "refused" if re.search(r"HTTP 40[013]", health.detail) else "unreachable"
