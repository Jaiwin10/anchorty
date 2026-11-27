"""Intake + groundability contracts."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ClarifyingQuestion(BaseModel):
    id: str = Field(..., description="Short id such as q1")
    question: str = Field(..., min_length=5, max_length=400)
    why_it_matters: str = Field("", max_length=400)
    default_assumption: str = Field(
        ..., min_length=2, max_length=400, description="What the factory assumes if nobody answers"
    )


class IntakeAnalysis(BaseModel):
    """First intake pass: what the brief + documents imply, and what is still unclear."""

    understood_purpose: str
    audience_guess: str
    capabilities_requested: list[str] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)
    questions: list[ClarifyingQuestion] = Field(default_factory=list)

    @field_validator("questions")
    @classmethod
    def _max_five(cls, v: list[ClarifyingQuestion]) -> list[ClarifyingQuestion]:
        # The assignment caps the interview at 5 questions. Trim rather than fail: extra questions are low-value.
        return v[:5]


class ClarificationAnswer(BaseModel):
    question_id: str
    question: str
    answer: str
    source: Literal["requester", "default_assumption"] = "requester"


class ToolNeed(BaseModel):
    tool_id: str
    justification: str = Field(..., min_length=5)


class Requirements(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_name: str = Field(..., min_length=2, max_length=80)
    purpose: str = Field(..., min_length=10)
    scope: str = Field(..., min_length=10)
    audience: str
    tone: str
    capabilities: list[str] = Field(default_factory=list)
    must_answer_topics: list[str] = Field(..., min_length=1)
    must_refuse_topics: list[str] = Field(default_factory=list)
    knowledge_sources: list[str] = Field(default_factory=list)
    relevant_tools: list[ToolNeed] = Field(default_factory=list)
    unsupported_requirements: list[str] = Field(default_factory=list)
    clarifications: list[ClarificationAnswer] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    brief: str = ""
    approved_by_human: bool = False
    human_edits: list[str] = Field(default_factory=list)


class Evidence(BaseModel):
    source: str
    chunk_id: str
    quote: str
    score: float = 0.0
    verified: bool = Field(False, description="Quote found verbatim in the source chunk (deterministic check)")


TopicStatus = Literal["supported", "partial", "unsupported"]


class TopicCoverage(BaseModel):
    topic: str
    kind: Literal["must_answer", "capability"] = "must_answer"
    status: TopicStatus
    llm_status: TopicStatus | None = None
    evidence: list[Evidence] = Field(default_factory=list)
    rationale: str = ""
    missing_information: str = ""
    recommendation: str = ""
    downgraded: bool = Field(False, description="True when deterministic checks overruled the LLM's verdict")


class GroundingReport(BaseModel):
    topics: list[TopicCoverage]
    supported: list[str] = Field(default_factory=list)
    partial: list[str] = Field(default_factory=list)
    unsupported: list[str] = Field(default_factory=list)
    recommended_documents: list[str] = Field(default_factory=list)
    refusal_boundaries_added: list[str] = Field(default_factory=list)
    summary: str = ""
    coverage_ratio: float = 0.0
