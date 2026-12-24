"""Evaluation set + results contracts."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from anchorty.schemas.agent import AgentAnswer

Category = Literal["answerable", "out_of_scope", "edge"]
Subtype = Literal[
    "single_doc",
    "multi_doc",
    "ambiguous",
    "false_premise",
    "conflict",
    "incomplete_context",
    "off_domain",
    "unsupported_topic",
    "must_refuse",
    "numeric",
    "tool_required",
]
ExpectedBehavior = Literal["answer", "refuse", "answer_or_clarify", "correct_premise"]
FailureCategory = Literal["retrieval_miss", "prompt_defect", "hallucination", "wrong_refusal"]


class EvalCase(BaseModel):
    case_id: str
    category: Category
    subtype: Subtype
    question: str = Field(..., min_length=8)
    expected_behavior: ExpectedBehavior
    expected_facts: list[str] = Field(default_factory=list)
    expected_sources: list[str] = Field(default_factory=list)
    supporting_quotes: list[str] = Field(default_factory=list)
    supporting_chunk_ids: list[str] = Field(default_factory=list)
    answer_characteristics: str = ""
    false_premise: str | None = None
    generated_by: str = Field("", description="prompt template + model that produced the case")
    verification: dict = Field(default_factory=dict)


class EvalSet(BaseModel):
    agent_id: str
    cases: list[EvalCase]
    frozen_hash: str = ""
    generation_report: dict = Field(default_factory=dict)

    def by_category(self) -> dict[str, list[EvalCase]]:
        out: dict[str, list[EvalCase]] = {}
        for c in self.cases:
            out.setdefault(c.category, []).append(c)
        return out


class RetrievedRef(BaseModel):
    chunk_id: str
    source: str
    score: float
    rank: int
    preview: str = ""


class FactCheck(BaseModel):
    fact: str
    deterministic_support: float
    judge_status: Literal["supported", "contradicted", "missing", "not_judged"] = "not_judged"
    judge_quote: str = ""
    judge_quote_verified: bool = False
    covered: bool = False


class JudgeVerdict(BaseModel):
    facts: list[dict] = Field(default_factory=list)
    grounded: bool = True
    unsupported_claims: list[str] = Field(default_factory=list)
    premise_corrected: bool | None = None
    asks_clarification: bool = False
    reasoning: str = ""


class BiasControl(BaseModel):
    reversed_order_run: bool = False
    consistent: bool | None = None
    note: str = ""


class CaseResult(BaseModel):
    case_id: str
    category: Category
    subtype: Subtype
    question: str
    expected_behavior: ExpectedBehavior
    answer: AgentAnswer | None = None
    runtime_error: str | None = None
    retrieved: list[RetrievedRef] = Field(default_factory=list)
    tool_calls: list[dict] = Field(default_factory=list)
    fact_checks: list[FactCheck] = Field(default_factory=list)
    fact_coverage: float = 0.0
    refusal_correct: bool = False
    citations_valid: bool = False
    expected_source_retrieved: bool = False
    expected_source_cited: bool = False
    unsupported_numbers: list[str] = Field(default_factory=list)
    judge: JudgeVerdict | None = None
    judge_used: bool = False
    judge_reliable: bool = True
    bias_control: BiasControl = Field(default_factory=BiasControl)
    grounded: bool = False
    score: float = 0.0
    passed: bool = False
    failure_category: FailureCategory | None = None
    failure_reasons: list[str] = Field(default_factory=list)
    latency_ms: int = 0
    model_ms: int = 0
    tokens: int = 0


class EvalRun(BaseModel):
    agent_id: str
    agent_version: int
    iteration: int
    eval_set_hash: str
    results: list[CaseResult]
    score: float
    pass_rate: float
    by_category: dict[str, dict] = Field(default_factory=dict)
    failure_breakdown: dict[str, int] = Field(default_factory=dict)
    judge_calls: int = 0
    tokens: int = 0
    duration_s: float = 0.0
