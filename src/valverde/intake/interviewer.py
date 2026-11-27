"""Module 1 - Intake interviewer.

Two LLM passes:
  1. analyze(): read brief + document profiles -> understanding, ambiguities, <=5 clarifying questions.
  2. build_requirements(): brief + answers (or recorded default assumptions) -> structured Requirements.
Deterministic post-processing then enforces invariants the model cannot be trusted with (question cap,
real filenames as knowledge sources, only registered tool ids, no duplicate topics).
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from valverde.document_processing.loaders import LoadedDocument
from valverde.document_processing.profile import render_profiles
from valverde.llm import ChatMessage, LLMClient
from valverde.schemas.requirements import ClarificationAnswer, IntakeAnalysis, Requirements, ToolNeed
from valverde.tools.registry import load_registry
from valverde.utils.prompts import render_prompt
from valverde.utils.text import normalize, truncate

MAX_QUESTIONS = 5
PROFILE_CHAR_BUDGET = 7000


class _RequirementsDraft(BaseModel):
    agent_name: str = "Knowledge Assistant"
    purpose: str
    scope: str
    audience: str = "general staff"
    tone: str = "professional and concise"
    capabilities: list[str] = Field(default_factory=list)
    must_answer_topics: list[str] = Field(default_factory=list)
    must_refuse_topics: list[str] = Field(default_factory=list)
    knowledge_sources: list[str] = Field(default_factory=list)
    relevant_tools: list[dict] = Field(default_factory=list)
    unsupported_requirements: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


def tools_for_prompt() -> str:
    lines = []
    for spec in load_registry().values():
        lines.append(f"- {spec.id}: {spec.description} Use when: {spec.when_to_use}")
    return "\n".join(lines)


def _dedupe(items: list[str], limit: int) -> list[str]:
    seen, out = set(), []
    for it in items:
        key = normalize(it)
        if key and key not in seen:
            seen.add(key)
            out.append(it.strip())
    return out[:limit]


def folder_digest(docs: list[LoadedDocument]) -> str:
    per_doc = max(300, PROFILE_CHAR_BUDGET // max(1, len(docs)) - 250)
    return truncate(render_profiles(docs, preview_chars=per_doc), PROFILE_CHAR_BUDGET + 1500)


def answers_from_defaults(analysis: IntakeAnalysis, provided: dict[str, str] | None = None) -> list[ClarificationAnswer]:
    """Merge requester answers with default assumptions for unanswered questions (unattended mode)."""
    provided = provided or {}
    out = []
    for q in analysis.questions:
        ans = (provided.get(q.id) or "").strip()
        if ans:
            out.append(ClarificationAnswer(question_id=q.id, question=q.question, answer=ans, source="requester"))
        else:
            out.append(ClarificationAnswer(question_id=q.id, question=q.question, answer=q.default_assumption, source="default_assumption"))
    return out


class IntakeInterviewer:
    def __init__(self, client: LLMClient):
        self.client = client

    def analyze(self, brief: str, docs: list[LoadedDocument]) -> IntakeAnalysis:
        if len(brief.strip()) < 15:
            raise ValueError("The brief is too short to build an agent from; describe the assistant in a sentence or two.")
        prompt = render_prompt("intake_prompt", brief=brief.strip(), profiles=folder_digest(docs), max_questions=MAX_QUESTIONS)
        analysis, _ = self.client.structured([ChatMessage(role="user", content=prompt)], IntakeAnalysis, "generator", max_tokens=1500)
        seen_ids = set()
        for i, q in enumerate(analysis.questions, start=1):
            if not q.id or q.id in seen_ids:
                q.id = f"q{i}"
            seen_ids.add(q.id)
        analysis.questions = analysis.questions[:MAX_QUESTIONS]
        return analysis

    def build_requirements(
        self,
        brief: str,
        docs: list[LoadedDocument],
        analysis: IntakeAnalysis,
        answers: list[ClarificationAnswer],
    ) -> Requirements:
        clar = "\n".join(
            f"- Q: {a.question}\n  A ({'requester' if a.source == 'requester' else 'default assumption'}): {a.answer}" for a in answers
        ) or "(no clarifying questions were needed)"
        prompt = render_prompt(
            "requirements_prompt", brief=brief.strip(), clarifications=clar, profiles=folder_digest(docs), tools=tools_for_prompt()
        )
        draft, _ = self.client.structured([ChatMessage(role="user", content=prompt)], _RequirementsDraft, "generator", max_tokens=2000)
        registry = load_registry()
        tools = []
        for t in draft.relevant_tools:
            tid = str(t.get("tool_id", "")).strip()
            just = str(t.get("justification", "")).strip()
            if tid in registry and len(just) >= 5 and tid not in {x.tool_id for x in tools}:
                tools.append(ToolNeed(tool_id=tid, justification=just))
        ok_files = [d.filename for d in docs if d.ok]
        assumptions = list(draft.assumptions)
        for a in answers:
            if a.source == "default_assumption":
                assumptions.append(f"{a.question} -> assumed: {a.answer}")
        must_answer = _dedupe(draft.must_answer_topics, 12) or _dedupe(draft.capabilities, 8)
        if not must_answer:
            raise ValueError("Requirements extraction produced no must-answer topics; the brief may be too vague.")
        return Requirements(
            agent_name=truncate(draft.agent_name.strip() or "Knowledge Assistant", 80),
            purpose=draft.purpose.strip(),
            scope=draft.scope.strip(),
            audience=draft.audience.strip() or analysis.audience_guess,
            tone=draft.tone.strip(),
            capabilities=_dedupe(draft.capabilities, 12),
            must_answer_topics=must_answer,
            must_refuse_topics=_dedupe(draft.must_refuse_topics, 8),
            knowledge_sources=ok_files,
            relevant_tools=tools,
            unsupported_requirements=_dedupe(draft.unsupported_requirements, 10),
            clarifications=answers,
            assumptions=_dedupe(assumptions, 20),
            brief=brief.strip(),
        )
