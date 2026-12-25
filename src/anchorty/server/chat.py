"""Talking to an agent, whether tested or still a draft."""

from __future__ import annotations

import threading
from collections import OrderedDict

from anchorty.document_processing.loaders import load_folder
from anchorty.llm import LLMClient, LLMError, LLMUnavailableError, RunContext, run_scope
from anchorty.pipeline import Workspace
from anchorty.pipeline.factory import load_artifact
from anchorty.pipeline.halt import describe
from anchorty.retrieval.index import index_fingerprint
from anchorty.runtime import AgentRuntime
from anchorty.schemas.agent import AgentDefinition, definition_hash
from anchorty.server.db import ServerDB
from anchorty.server.errors import ApiError
from anchorty.server.files import web_pages
from anchorty.server.providers import KEY_TROUBLE
from anchorty.server.releases import tested_model
from anchorty.undertow.graph import KnowledgeGraph
from anchorty.undertow.rulings import load_rulings
from anchorty.utils.text import quote_in_text

MAX_LOADED = 16
MAX_MESSAGE_CHARS = 4000
TURN_TOKENS = 40_000


class Runtimes:
    """Recently used agents, kept loaded with their search index."""

    def __init__(self) -> None:
        self._loaded: OrderedDict[str, AgentRuntime] = OrderedDict()
        self._lock = threading.Lock()
        self._building: dict[str, threading.Lock] = {}

    def get(self, ws: Workspace, client: LLMClient) -> tuple[AgentRuntime, bool]:
        final = load_artifact(ws, "agent_definition.json")
        raw, tested = final or load_artifact(ws, "draft_definition.json"), final is not None
        if not raw:
            raise ApiError(409, "no_draft_yet", "This agent has no draft to talk to yet.")
        definition = AgentDefinition.model_validate(raw)
        key = f"{ws.agent_id}:{definition_hash(definition)}"
        with self._lock:
            building = self._building.setdefault(key, threading.Lock())
        with building:  # two first messages at once must not build the same index twice
            with self._lock:
                runtime = self._loaded.get(key)
            if runtime is None:
                docs = load_folder(ws.documents_dir)
                k = definition.knowledge
                folder = ws.index_root / index_fingerprint([d for d in docs if d.ok], k.chunking, k.embedding)
                runtime = AgentRuntime(definition, docs, client, index_dir=folder)
        with self._lock:
            self._loaded[key] = runtime
            self._loaded.move_to_end(key)
            while len(self._loaded) > MAX_LOADED:
                old, _ = self._loaded.popitem(last=False)
                self._building.pop(old, None)
        return runtime.with_client(client), tested

    def forget(self, agent_id: str) -> None:
        with self._lock:
            for key in [k for k in self._loaded if k.startswith(f"{agent_id}:")]:
                del self._loaded[key]
                self._building.pop(key, None)


def _open_conflicts(ws: Workspace, passages: list[str]) -> list[str]:
    """Undecided conflicts that the passages behind this answer are part of."""
    raw = load_artifact(ws, "undertow/knowledge_graph.json")
    if not raw or not passages:
        return []
    rulings = load_rulings(ws.rulings_path)
    return [c.key for c in KnowledgeGraph.model_validate(raw).confirmed_conflicts()
            if c.key not in rulings and any(quote_in_text(cl.quote, p) for cl in c.claims for p in passages)]


def reply(ws: Workspace, runtime: AgentRuntime, tested: bool, message: str, history: list[dict]) -> dict:
    past = [{"role": m["role"], "content": m["text"]} for m in history if m.get("text")]
    try:
        with run_scope(RunContext(stage="chat", token_budget=TURN_TOKENS)):
            turn = runtime.answer(message, past)
    except LLMUnavailableError as exc:
        halt = describe(exc, "chat")
        if KEY_TROUBLE.search(halt.detail):
            raise ApiError(409, "key_refused", "The AI provider refused this key.") from exc
        if halt.kind == "daily_quota":
            raise ApiError(429, "allowance_used_up", "The AI allowance of this key is used up for now.", retry_after=halt.retry_after) from exc
        raise ApiError(503, "provider_unavailable", "The AI provider is not answering. Try again in a moment.") from exc
    except LLMError as exc:
        raise ApiError(502, "model_answer_unusable", "The AI model gave an answer that could not be used. Try again.") from exc
    web = web_pages(ws.documents_dir)
    cited = {c.chunk_id for c in turn.answer.citations}
    return {
        "text": turn.answer.answer, "declined": turn.answer.refused, "why_declined": turn.answer.refusal_reason, "confidence": turn.answer.confidence,
        "citations": [{"source": c.source, "quote": c.quote, "url": web.get(c.source, {}).get("url")} for c in turn.answer.citations], "tested": tested,
        "conflicts": _open_conflicts(ws, [h.chunk.text for h in turn.retrieval.hits if h.chunk.chunk_id in cited]),
        "version": runtime.definition.version if tested else None,
    }


def as_tested(agent: dict) -> dict:
    """People talk to the model that passed the tests, not to one the owner has only just picked."""
    return {**agent, "model": tested_model(agent)} if agent.get("release") else agent


def paying_client(db: ServerDB, clients, agent: dict, user: dict, free_chats: int) -> LLMClient:  # noqa: ANN001
    """The key behind one message. The site's own key only pays within the daily allowance its owner has set."""
    if agent.get("example"):
        usable = [k["provider"] for k in db.keys(user["id"]) if k["status"] == "working"]
        if usable:
            return clients.for_agent({**agent, "user_id": user["id"], "provider": usable[0], "funding": "own"})[1]
    elif agent["funding"] == "own":
        return clients.for_agent(as_tested(agent))[1]
    if free_chats <= 0:
        raise ApiError(402, "key_needed", "Add an AI key to talk to this agent.")
    if not db.count_today(f"chat:{user.get('google_sub') or user['id']}", free_chats):
        raise ApiError(429, "free_chats_used_up", "Today's free messages are used up. Add an AI key to continue.", per_day=free_chats)
    return clients.for_agent({**agent, "provider": clients.pool_provider(), "funding": "pool"})[1]

