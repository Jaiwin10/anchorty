"""Module 8 - Generic runtime for any ANCHORTY agent definition.

Loads a definition + its documents, (re)builds or loads the knowledge index, enforces the tool allow-list,
runs a bounded tool loop, validates the output contract and verifies citations against what was actually
retrieved. Every turn returns a full execution trace for the UI, the judge and Undertow.
"""

from __future__ import annotations

import copy
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel

from anchorty.document_processing.loaders import LoadedDocument, load_folder
from anchorty.llm import ChatMessage, LLMClient, StructuredOutputError
from anchorty.retrieval import KnowledgeIndex, RetrievalResult, Retriever
from anchorty.schemas.agent import AgentAnswer, AgentDefinition, AgentTurn, Citation
from anchorty.tools.base import ToolContext, ToolError
from anchorty.tools.registry import ToolExecutor, load_registry
from anchorty.utils.jsonx import read_json
from anchorty.utils.prompts import render_prompt
from anchorty.utils.text import quote_in_text

MAX_TOOL_ROUNDS = 3
HISTORY_TURNS = 3


class RuntimeLoadError(RuntimeError):
    pass


class _QueryRewrite(BaseModel):
    query: str


@dataclass
class TurnResult:
    question: str
    answer: AgentAnswer
    retrieval: RetrievalResult
    tool_calls: list[dict] = field(default_factory=list)
    trace: list[dict] = field(default_factory=list)
    invalid_citations: list[dict] = field(default_factory=list)
    tokens: int = 0
    latency_ms: int = 0
    model_ms: int = 0  # the model's own time, without waiting for rate limits
    short_circuit: str | None = None
    owner_rulings: list[str] = field(default_factory=list)  # what the owner told this agent about conflicting documents

    def retrieved_ids(self) -> list[str]:
        return [h.chunk.chunk_id for h in self.retrieval.hits]


class AgentRuntime:
    def __init__(
        self,
        definition: AgentDefinition,
        docs: list[LoadedDocument],
        client: LLMClient,
        index: KnowledgeIndex | None = None,
        index_dir: Path | None = None,
        tool_overrides: dict | None = None,
        offline_tools: bool = False,
    ):
        self.definition = definition
        self.client = client
        self.docs = [d for d in docs if d.ok]
        self._check_sources()
        k = definition.knowledge
        if index is not None:
            self.index = index
        elif index_dir is not None:
            self.index = KnowledgeIndex.load_or_build(self.docs, k.chunking, k.embedding, index_dir)
        else:
            self.index = KnowledgeIndex.build(self.docs, k.chunking, k.embedding, None)
        self.retriever = Retriever(self.index)
        registry = load_registry()
        unknown = [b.tool_id for b in definition.tools if b.tool_id not in registry]
        if unknown:
            raise RuntimeLoadError(f"Definition references unregistered tools: {unknown}")
        csv_docs = {d.filename: d for d in self.docs if d.tabular}
        self.tools = ToolExecutor(definition.tools, ToolContext(csv_documents=csv_docs, offline=offline_tools), overrides=tool_overrides)
        self._system_prompt = self._build_system_prompt()

    # ------------------------------------------------------------------ setup
    def _check_sources(self) -> None:
        have = {d.sha256 for d in self.docs}
        have_names = {d.filename for d in self.docs}
        missing = [s.filename for s in self.definition.knowledge.sources if s.sha256 not in have and s.filename not in have_names]
        if missing:
            raise RuntimeLoadError(f"Knowledge documents missing for this agent: {missing}")

    def _build_system_prompt(self) -> str:
        registry = load_registry()
        if self.definition.tools:
            tools = "\n" + "\n".join(
                f"- {b.tool_id}: {registry[b.tool_id].description} Arguments: {json.dumps(registry[b.tool_id].input_schema_doc)}"
                for b in self.definition.tools
            )
        else:
            tools = "none (do not emit tool_call)"
        protocol = render_prompt(
            "runtime_protocol",
            max_words=self.definition.output_contract.max_answer_words,
            min_citations=self.definition.output_contract.min_citations,
            refusal_message=self.definition.refusal_policy.refusal_message,
            tools=tools,
        )
        return self.definition.render_system_prompt() + "\n\n" + protocol

    def with_client(self, client: LLMClient) -> AgentRuntime:
        """The same loaded agent, paid for by another key."""
        other = copy.copy(self)
        other.client = client
        return other

    @property
    def system_prompt(self) -> str:
        return self._system_prompt

    @classmethod
    def from_bundle(cls, agent_dir: Path, client: LLMClient, definition_file: str = "agent_definition.json", **kw) -> AgentRuntime:
        """Load an agent directory: <dir>/artifacts/agent_definition.json + <dir>/documents/."""
        agent_dir = Path(agent_dir)
        def_path = agent_dir / "artifacts" / definition_file
        if not def_path.exists():
            def_path = agent_dir / definition_file
        if not def_path.exists():
            raise RuntimeLoadError(f"No agent definition found in {agent_dir}")
        try:
            definition = AgentDefinition.model_validate(read_json(def_path))
        except Exception as exc:
            raise RuntimeLoadError(f"Invalid agent definition {def_path}: {exc}") from exc
        docs_dir = agent_dir / "documents"
        if not docs_dir.is_dir():
            raise RuntimeLoadError(f"Documents folder missing: {docs_dir}")
        return cls(definition, load_folder(docs_dir), client, index_dir=agent_dir / "index", **kw)

    # ------------------------------------------------------------------ turns
    def _retrieval_query(self, question: str, history: list[dict]) -> str:
        q = question
        if history and len(question.split()) < 9:
            last_user = next((h["content"] for h in reversed(history) if h["role"] == "user"), "")
            q = f"{last_user} {question}".strip()
        if self.definition.knowledge.retrieval.query_expansion:
            prompt = render_prompt("query_expansion_prompt", domain=self.definition.purpose, question=q)
            try:
                rw, _ = self.client.structured([ChatMessage(role="user", content=prompt)], _QueryRewrite, "agent", max_tokens=200, retries=1)
                q = f"{q} {rw.query}"
            except StructuredOutputError:
                pass  # expansion is an optimisation; the plain query is still valid
        return q

    def _verify_citations(self, answer: AgentAnswer, result: RetrievalResult, tool_calls: list[dict]) -> tuple[list[Citation], list[dict]]:
        by_id = {h.chunk.chunk_id: h.chunk for h in result.hits}
        sources = {h.chunk.source for h in result.hits}
        tool_sources = {f"tool:{c['tool']}" for c in tool_calls if c.get("ok")}
        valid, invalid = [], []
        for c in answer.citations:
            cid = (c.chunk_id or "").strip("[] ")
            chunk = by_id.get(cid) or (next((ch for k, ch in by_id.items() if cid and k.endswith(cid)), None))
            if chunk is not None:
                if c.quote and not quote_in_text(c.quote, chunk.text, threshold=0.8):
                    invalid.append({**c.model_dump(), "problem": "quote not found in cited chunk"})
                    continue
                valid.append(Citation(source=chunk.source, chunk_id=chunk.chunk_id, quote=c.quote))
            elif c.source in tool_sources or c.source in sources and not cid:
                valid.append(c)
            else:
                invalid.append({**c.model_dump(), "problem": "cites evidence that was not retrieved"})
        return valid, invalid

    def answer(self, question: str, history: list[dict] | None = None) -> TurnResult:
        t0 = time.perf_counter()
        history = history or []
        question = question.strip()
        if not question:
            raise ValueError("Empty question")
        rq = self._retrieval_query(question, history)
        retrieval = self.retriever.search(rq, self.definition.knowledge.retrieval)
        trace: list[dict] = [
            {
                "step": "retrieval",
                "query": rq,
                "diagnostics": retrieval.diagnostics,
                "hits": [{"chunk_id": h.chunk.chunk_id, "score": round(h.vector_score, 3), "bm25_rank": h.bm25_rank} for h in retrieval.hits],
            }
        ]

        policy = self.definition.refusal_policy
        if policy.refuse_when_no_evidence and not retrieval.hits and not self.definition.tools:
            ans = AgentAnswer(answer=policy.refusal_message, refused=True, refusal_reason="No relevant evidence in the knowledge base.", confidence="high")
            trace.append({"step": "guard", "note": "no evidence retrieved and no tools attached: refused without calling the model"})
            return TurnResult(question, ans, retrieval, [], trace, [], 0, int((time.perf_counter() - t0) * 1000), short_circuit="no_evidence")

        messages = [ChatMessage(role="system", content=self._system_prompt)]
        for h in history[-HISTORY_TURNS * 2 :]:
            messages.append(ChatMessage(role=h["role"], content=h["content"]))
        messages.append(ChatMessage(role="user", content=f"QUESTION: {question}\n\nEVIDENCE:\n{retrieval.context_block()}"))

        tools = self.tools.for_turn()
        tool_calls: list[dict] = []
        tokens = model_ms = 0
        final: AgentTurn | None = None
        for round_no in range(MAX_TOOL_ROUNDS + 1):
            turn, resp = self.client.structured(messages, AgentTurn, "agent", max_tokens=1200)
            tokens += resp.total_tokens
            model_ms += resp.latency_ms
            trace.append(
                {"step": "model", "round": round_no, "type": turn.type, "tokens": resp.total_tokens, "cached": resp.cached, "provider": f"{resp.provider}:{resp.model}"}
            )
            if turn.type == "final":
                final = turn
                break
            if round_no == MAX_TOOL_ROUNDS:
                break
            call: dict = {"tool": turn.tool, "arguments": turn.arguments}
            try:
                result = tools.call(turn.tool or "", turn.arguments)
                call.update(ok=True, result=result)
                payload = json.dumps(result, ensure_ascii=False)[:4000]
            except ToolError as exc:
                call.update(ok=False, error=str(exc))
                payload = json.dumps({"error": str(exc)})
            tool_calls.append(call)
            trace.append({"step": "tool", **{k: v for k, v in call.items() if k != "result"}, "result_preview": payload[:300]})
            messages.append(ChatMessage(role="assistant", content=json.dumps({"type": "tool_call", "tool": turn.tool, "arguments": turn.arguments})))
            messages.append(
                ChatMessage(role="user", content=f"TOOL_RESULT ({turn.tool}): {payload}\nNow continue: reply with a final answer JSON or another tool_call.")
            )
        if final is None:
            final = AgentTurn(
                type="final", answer="I couldn't complete that request within the tool-call limit.", refused=True,
                refusal_reason="tool loop limit reached", confidence="low",
            )
        ans = AgentAnswer(
            answer=(final.answer or "").strip() or (policy.refusal_message if final.refused else ""),
            citations=final.citations,
            refused=final.refused,
            refusal_reason=final.refusal_reason,
            confidence=final.confidence,
        )
        valid, invalid = self._verify_citations(ans, retrieval, tool_calls)
        ans.citations = valid
        if invalid:
            trace.append({"step": "citation_check", "invalid": invalid})
        return TurnResult(question, ans, retrieval, tool_calls, trace, invalid, tokens, int((time.perf_counter() - t0) * 1000),
                          model_ms=model_ms, owner_rulings=list(self.definition.owner_rulings))
