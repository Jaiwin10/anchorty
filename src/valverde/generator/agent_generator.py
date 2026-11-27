"""Module 3 - Agent generator.

The LLM drafts prose (prompt sections) and suggests parameters. The factory then *assembles* the
definition deterministically: real document hashes, clamped numeric parameters, gated tool bindings,
a fixed output contract, and non-negotiable grounding/refusal rules appended if the draft omitted them.
The result validates against AgentDefinition (extra fields forbidden, no executable content).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from pydantic import BaseModel, Field

from valverde import __version__
from valverde.config import Settings
from valverde.document_processing.loaders import LoadedDocument
from valverde.generator.tool_selection import ToolDecision, select_tools
from valverde.llm import ChatMessage, LLMClient
from valverde.schemas.agent import (
    AgentDefinition,
    ChunkingConfig,
    EmbeddingConfig,
    GenerationMeta,
    KnowledgeConfig,
    KnowledgeSource,
    OutputContract,
    PromptSection,
    RefusalPolicy,
    RetrievalConfig,
)
from valverde.schemas.requirements import GroundingReport, Requirements
from valverde.utils.prompts import prompt_hash, render_prompt
from valverde.utils.text import normalize, truncate

SECTION_TITLES = {
    "identity": "Identity",
    "scope": "Scope",
    "grounding": "Grounding rules",
    "citations": "Citations",
    "refusals": "Refusals",
    "conflicts": "Conflicts and false assumptions",
    "tools": "Tools",
    "format": "Answer format",
    "learned_rules": "Learned rules (from evaluation)",
}

HARD_GROUNDING_RULES = (
    "Hard rules: use only the EVIDENCE passages supplied with the question (and tool results). "
    "Never rely on general knowledge for facts. Never invent or estimate numbers, dates, amounts, names or codes. "
    "If the evidence does not contain the answer, say so and refuse."
)

_CODE_RE = re.compile(r"\b[A-Z]{2,5}-?\d{2,6}\b")


class _Draft(BaseModel):
    purpose: str = ""
    audience: str = ""
    tone: str = ""
    supported_topics: list[str] = Field(default_factory=list)
    sections: dict[str, str] = Field(default_factory=dict)
    refusal_message: str = ""
    safety_rules: list[str] = Field(default_factory=list)
    retrieval: dict = Field(default_factory=dict)
    chunking: dict = Field(default_factory=dict)
    tool_choices: list[dict] = Field(default_factory=list)


@dataclass
class GenerationReport:
    tool_decisions: list[ToolDecision]
    parameter_adjustments: list[str] = field(default_factory=list)
    injected_rules: list[str] = field(default_factory=list)
    draft: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "tool_decisions": [d.to_dict() for d in self.tool_decisions],
            "parameter_adjustments": self.parameter_adjustments,
            "injected_rules": self.injected_rules,
            "llm_draft": self.draft,
        }


def _clamp(value, lo, hi, name: str, notes: list[str], default):  # noqa: ANN001
    try:
        v = type(default)(value)
    except (TypeError, ValueError):
        notes.append(f"{name}: invalid value {value!r}, used default {default}")
        return default
    if v < lo or v > hi:
        nv = max(lo, min(hi, v))
        notes.append(f"{name}: {v} clamped to {nv} (allowed {lo}-{hi})")
        return nv
    return v


def format_section(contract: OutputContract) -> str:
    return (
        f"Reply in the JSON output contract. Keep answers under {contract.max_answer_words} words, lead with the direct "
        "answer, then any conditions or exceptions that apply. Use the audience's vocabulary. "
        f"Include at least {contract.min_citations} citation(s) for any factual answer."
    )


class AgentGenerator:
    def __init__(self, client: LLMClient, settings: Settings):
        self.client = client
        self.settings = settings

    def draft(self, req: Requirements, grounding: GroundingReport, kb_stats: dict, risks: str) -> _Draft:
        req_view = req.model_dump(include={
            "agent_name", "purpose", "scope", "audience", "tone", "capabilities", "must_answer_topics",
            "must_refuse_topics", "relevant_tools", "assumptions",
        })
        grounding_view = {"supported": grounding.supported, "partial": grounding.partial, "unsupported": grounding.unsupported}
        prompt = render_prompt(
            "agent_generation_prompt",
            requirements=json.dumps(req_view, indent=1),
            grounding=json.dumps(grounding_view, indent=1),
            kb_stats=json.dumps({k: kb_stats.get(k) for k in ("chunks", "sources", "avg_chunk_chars")}),
            risks=risks or "(none detected)",
        )
        draft, _ = self.client.structured([ChatMessage(role="user", content=prompt)], _Draft, "generator", max_tokens=3500)
        return draft

    def assemble(
        self,
        agent_id: str,
        req: Requirements,
        grounding: GroundingReport,
        docs: list[LoadedDocument],
        draft: _Draft,
        version: int = 1,
    ) -> tuple[AgentDefinition, GenerationReport]:
        notes: list[str] = []
        injected: list[str] = []
        ok_docs = [d for d in docs if d.ok]
        has_csv = any(d.kind == "csv" for d in ok_docs)
        has_codes = any(_CODE_RE.search(d.text[:20000]) for d in ok_docs)

        r = draft.retrieval or {}
        mode = r.get("mode", "hybrid")
        if mode not in ("vector", "hybrid"):
            notes.append(f"retrieval.mode: invalid {mode!r}, used hybrid")
            mode = "hybrid"
        if (has_csv or has_codes) and mode != "hybrid":
            notes.append("retrieval.mode: forced to hybrid because documents contain codes/tabular records (lexical match needed)")
            mode = "hybrid"
        retrieval = RetrievalConfig(
            top_k=_clamp(r.get("top_k", 6), 3, 10, "retrieval.top_k", notes, 6),
            mode=mode,
            min_score=_clamp(r.get("min_score", 0.15), 0.05, 0.35, "retrieval.min_score", notes, 0.15),
            max_chunks_per_doc=4,
        )
        c = draft.chunking or {}
        size = _clamp(c.get("chunk_size", self.settings.default_chunk_size), 400, 1600, "chunking.chunk_size", notes, self.settings.default_chunk_size)
        overlap = _clamp(c.get("chunk_overlap", self.settings.default_chunk_overlap), 0, size // 4, "chunking.chunk_overlap", notes, min(self.settings.default_chunk_overlap, size // 4))
        max_rows = max((len(d.rows) for d in ok_docs if d.kind == "csv"), default=0)
        chunking = ChunkingConfig(chunk_size=size, chunk_overlap=overlap, csv_rows_per_chunk=1 if max_rows <= 600 else 5)

        bindings, decisions = select_tools(draft.tool_choices, req, docs)

        contract = OutputContract()
        sections_in = {k: (v or "").strip() for k, v in (draft.sections or {}).items()}
        must_refuse = list(dict.fromkeys(req.must_refuse_topics))
        unsupported = list(dict.fromkeys(grounding.unsupported + [b for b in grounding.refusal_boundaries_added if b not in grounding.unsupported]))

        def sec(sid: str, fallback: str) -> str:
            text = sections_in.get(sid) or fallback
            return truncate(text, 3800)

        identity = sec("identity", f"You are {req.agent_name}. {req.purpose} You serve {req.audience}. Tone: {req.tone}.")
        scope = sec("scope", f"You answer questions about: {', '.join(req.must_answer_topics)}. Anything else is out of scope.")
        grounding_txt = sec("grounding", HARD_GROUNDING_RULES)
        if "invent" not in normalize(grounding_txt) and "never guess" not in normalize(grounding_txt):
            grounding_txt = f"{grounding_txt}\n{HARD_GROUNDING_RULES}"
            injected.append("grounding: hard no-invention rule appended")
        citations = sec("citations", "Cite the source filename and chunk id for every factual statement, with a short verbatim quote.")
        refusals = sec("refusals", "Politely decline anything outside your scope and say what you can help with instead.")
        listed = [t for t in must_refuse + unsupported if normalize(t)[:25] not in normalize(refusals)]
        if listed:
            refusals += "\nYou must decline questions about: " + "; ".join(listed) + "."
            injected.append(f"refusals: {len(listed)} boundary topic(s) listed explicitly")
        conflicts = sec(
            "conflicts",
            "If passages disagree, present each version with its source and say they conflict. If a question assumes something the evidence contradicts, correct it.",
        )
        tools_txt = sec("tools", "No tools are attached.")
        if not bindings:
            tools_txt = "No tools are attached. Answer from the evidence only."
        else:
            tools_txt = tools_txt if "no tools" not in normalize(tools_txt) else ""
            tools_txt = (tools_txt + "\n" if tools_txt else "") + "Attached tools: " + ", ".join(b.tool_id for b in bindings) + ". Use a tool only when the evidence alone cannot answer precisely."

        sections = [
            PromptSection(id="identity", title=SECTION_TITLES["identity"], text=identity),
            PromptSection(id="scope", title=SECTION_TITLES["scope"], text=scope),
            PromptSection(id="grounding", title=SECTION_TITLES["grounding"], text=grounding_txt),
            PromptSection(id="citations", title=SECTION_TITLES["citations"], text=citations),
            PromptSection(id="refusals", title=SECTION_TITLES["refusals"], text=refusals),
            PromptSection(id="conflicts", title=SECTION_TITLES["conflicts"], text=conflicts),
            PromptSection(id="tools", title=SECTION_TITLES["tools"], text=tools_txt),
            PromptSection(id="format", title=SECTION_TITLES["format"], text=format_section(contract)),
        ]
        supported_topics = list(dict.fromkeys([*(draft.supported_topics or []), *grounding.supported, *grounding.partial]))[:20]
        definition = AgentDefinition(
            agent_id=agent_id,
            name=req.agent_name,
            version=version,
            purpose=draft.purpose or req.purpose,
            audience=draft.audience or req.audience,
            tone=draft.tone or req.tone,
            supported_topics=[truncate(t, 120) for t in supported_topics],
            prompt_sections=sections,
            knowledge=KnowledgeConfig(
                sources=[
                    KnowledgeSource(doc_id=d.doc_id, filename=d.filename, kind=d.kind, sha256=d.sha256, chars=d.char_count) for d in ok_docs
                ],
                chunking=chunking,
                embedding=EmbeddingConfig(embedder=self.settings.embedder, backend=self.settings.vector_backend),
                retrieval=retrieval,
            ),
            tools=bindings,
            output_contract=contract,
            refusal_policy=RefusalPolicy(
                must_refuse_topics=must_refuse,
                unsupported_topics=unsupported,
                refusal_message=truncate(draft.refusal_message or RefusalPolicy().refusal_message, 300),
                refuse_when_no_evidence=True,
            ),
            safety_rules=[truncate(s, 300) for s in draft.safety_rules[:10]],
            meta=GenerationMeta(
                factory_version=__version__,
                models={role: " > ".join(chain) for role, chain in self.client.describe_routes().items()},
                prompt_hashes={"agent_generation_prompt": prompt_hash("agent_generation_prompt"), "runtime_protocol": prompt_hash("runtime_protocol")},
            ),
        )
        report = GenerationReport(tool_decisions=decisions, parameter_adjustments=notes, injected_rules=injected, draft=draft.model_dump())
        return definition, report

    def generate(
        self, agent_id: str, req: Requirements, grounding: GroundingReport, docs: list[LoadedDocument], kb_stats: dict, risks: str = ""
    ) -> tuple[AgentDefinition, GenerationReport]:
        d = self.draft(req, grounding, kb_stats, risks)
        return self.assemble(agent_id, req, grounding, docs, d)
