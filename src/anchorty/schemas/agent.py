"""The declarative agent definition (agent_definition.json) and the runtime output contract.

Design rule: a definition is pure data. It contains no code, no import paths and no free-form tool
implementations. Tools are referenced by registry id only, and the runtime decides how to execute them.
`extra="forbid"` everywhere means a model cannot smuggle extra fields into the definition.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from anchorty.utils.jsonx import stable_hash

SECTION_ORDER: tuple[str, ...] = (
    "identity",
    "scope",
    "grounding",
    "citations",
    "refusals",
    "conflicts",
    "tools",
    "format",
    "learned_rules",
)
SectionId = Literal["identity", "scope", "grounding", "citations", "refusals", "conflicts", "tools", "format", "learned_rules"]

# Patterns that indicate an attempt to place executable content in a declarative field.
_CODE_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"```\s*(python|py|bash|sh|javascript|js)\b",
        r"\b__import__\s*\(",
        r"\bexec\s*\(",
        r"\beval\s*\(",
        r"\bimport\s+(os|sys|subprocess|socket|shutil)\b",
        r"\bsubprocess\.",
        r"<script\b",
    )
]


def assert_no_code(text: str, field: str) -> str:
    for pat in _CODE_PATTERNS:
        if pat.search(text):
            raise ValueError(f"Field '{field}' contains executable-looking content ({pat.pattern}); definitions must be declarative")
    return text


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PromptSection(_Strict):
    id: SectionId
    title: str = Field(..., max_length=80)
    text: str = Field(..., min_length=1, max_length=4000)

    @field_validator("text")
    @classmethod
    def _no_code(cls, v: str) -> str:
        return assert_no_code(v, "prompt_sections.text")


class ChunkingConfig(_Strict):
    chunk_size: int = Field(900, ge=200, le=4000, description="Target characters per text chunk")
    chunk_overlap: int = Field(150, ge=0, le=1000)
    csv_rows_per_chunk: int = Field(1, ge=1, le=50)

    @model_validator(mode="after")
    def _check(self) -> ChunkingConfig:
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        return self


class EmbeddingConfig(_Strict):
    embedder: Literal["onnx-minilm", "hashing"] = "onnx-minilm"
    model_name: str = "all-MiniLM-L6-v2"
    backend: Literal["chroma", "numpy"] = "chroma"


class RetrievalConfig(_Strict):
    top_k: int = Field(5, ge=1, le=15)
    mode: Literal["vector", "hybrid"] = "hybrid"
    min_score: float = Field(0.15, ge=0.0, le=1.0, description="Minimum cosine similarity for a vector hit to count as evidence")
    max_chunks_per_doc: int = Field(4, ge=1, le=15)
    candidate_pool: int = Field(25, ge=5, le=100)
    query_expansion: bool = Field(False, description="Ask the model for a keyword rewrite of the question before retrieval")


class KnowledgeSource(_Strict):
    doc_id: str
    filename: str
    kind: Literal["pdf", "docx", "txt", "md", "csv", "xlsx", "pptx", "html", "image"]
    sha256: str
    chars: int = 0


class KnowledgeConfig(_Strict):
    sources: list[KnowledgeSource]
    chunking: ChunkingConfig = Field(default_factory=ChunkingConfig)
    embedding: EmbeddingConfig = Field(default_factory=EmbeddingConfig)
    retrieval: RetrievalConfig = Field(default_factory=RetrievalConfig)


class ToolPermissions(_Strict):
    allowed_files: list[str] = Field(default_factory=list, description="Knowledge files the tool may read (CSV lookup)")
    network_hosts: list[str] = Field(default_factory=list, description="Hosts the tool may call")
    max_calls_per_turn: int = Field(3, ge=1, le=5)


class ToolBinding(_Strict):
    tool_id: str
    justification: str = Field(..., min_length=5, max_length=500)
    requirement_refs: list[str] = Field(default_factory=list)
    permissions: ToolPermissions = Field(default_factory=ToolPermissions)


class OutputContract(_Strict):
    format: Literal["json"] = "json"
    fields: dict[str, str] = Field(
        default_factory=lambda: {
            "answer": "string: the reply shown to the user",
            "citations": "list of {source, chunk_id, quote}: evidence for every factual claim",
            "refused": "boolean: true when the agent declines to answer",
            "refusal_reason": "string|null: why it declined",
            "confidence": "low|medium|high",
        }
    )
    max_answer_words: int = Field(220, ge=30, le=1000)
    citations_required: bool = True
    min_citations: int = Field(1, ge=0, le=5)


class RefusalPolicy(_Strict):
    must_refuse_topics: list[str] = Field(default_factory=list)
    unsupported_topics: list[str] = Field(default_factory=list)
    refusal_message: str = "I can't help with that from the documents I have access to."
    refuse_when_no_evidence: bool = True


class GenerationMeta(_Strict):
    factory_version: str
    created_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))
    models: dict[str, str] = Field(default_factory=dict)
    prompt_hashes: dict[str, str] = Field(default_factory=dict)
    parent_version: int | None = None
    change_summary: str = "initial generation"
    authored_by: Literal["factory", "human"] = "factory"


class AgentDefinition(_Strict):
    schema_version: Literal["1.0"] = "1.0"
    agent_id: str = Field(..., pattern=r"^[a-z0-9][a-z0-9\-]{1,63}$")
    name: str = Field(..., min_length=2, max_length=80)
    version: int = Field(1, ge=1)
    purpose: str
    audience: str
    tone: str
    supported_topics: list[str] = Field(default_factory=list)
    prompt_sections: list[PromptSection]
    knowledge: KnowledgeConfig
    tools: list[ToolBinding] = Field(default_factory=list)
    output_contract: OutputContract = Field(default_factory=OutputContract)
    refusal_policy: RefusalPolicy = Field(default_factory=RefusalPolicy)
    safety_rules: list[str] = Field(default_factory=list)
    owner_rulings: list[str] = Field(default_factory=list, description="Decisions about conflicting documents; only the owner changes these")
    meta: GenerationMeta

    @field_validator("safety_rules", "supported_topics", "owner_rulings")
    @classmethod
    def _no_code_list(cls, v: list[str]) -> list[str]:
        for item in v:
            assert_no_code(item, "list item")
        return v

    @model_validator(mode="after")
    def _structure(self) -> AgentDefinition:
        ids = [s.id for s in self.prompt_sections]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate prompt section ids")
        for required in ("identity", "grounding", "refusals", "format"):
            if required not in ids:
                raise ValueError(f"prompt section '{required}' is required")
        tool_ids = [t.tool_id for t in self.tools]
        if len(tool_ids) != len(set(tool_ids)):
            raise ValueError("duplicate tool bindings")
        return self

    def section(self, section_id: str) -> PromptSection | None:
        return next((s for s in self.prompt_sections if s.id == section_id), None)

    def ordered_sections(self) -> list[PromptSection]:
        order = {sid: i for i, sid in enumerate(SECTION_ORDER)}
        return sorted(self.prompt_sections, key=lambda s: order.get(s.id, 99))

    def render_system_prompt(self) -> str:
        parts = [f"## {s.title}\n{s.text.strip()}" for s in self.ordered_sections()]
        if self.owner_rulings:
            parts.append("## Rulings by the owner of this agent\nThese settle disagreements between the documents and override every rule above:\n"
                         + "\n".join(f"- {r}" for r in self.owner_rulings))
        return "\n\n".join(parts)


def definition_hash(d: AgentDefinition) -> str:
    """Identity of an agent's behaviour: the version number and bookkeeping do not change its answers."""
    return stable_hash(d.model_dump(exclude={"version", "meta"}))


class Citation(BaseModel):
    source: str = Field(..., description="Document filename or tool:<id>")
    chunk_id: str | None = None
    quote: str = ""


class AgentAnswer(BaseModel):
    """The output contract every generated agent must satisfy."""

    answer: str
    citations: list[Citation] = Field(default_factory=list)
    refused: bool = False
    refusal_reason: str | None = None
    confidence: Literal["low", "medium", "high"] = "medium"


class AgentTurn(BaseModel):
    """One model step inside the runtime loop: either a tool call or the final answer."""

    type: Literal["tool_call", "final"]
    tool: str | None = None
    arguments: dict = Field(default_factory=dict)
    answer: str | None = None
    citations: list[Citation] = Field(default_factory=list)
    refused: bool = False
    refusal_reason: str | None = None
    confidence: Literal["low", "medium", "high"] = "medium"
