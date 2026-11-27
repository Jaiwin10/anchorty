from __future__ import annotations

import pytest
from pydantic import ValidationError

from anchorty import __version__
from anchorty.document_processing import load_bytes
from anchorty.generator.tool_selection import select_tools
from anchorty.schemas.agent import (
    AgentDefinition,
    GenerationMeta,
    KnowledgeConfig,
    KnowledgeSource,
    PromptSection,
)
from anchorty.schemas.requirements import ClarificationAnswer, IntakeAnalysis, Requirements, ToolNeed


def _definition(**over) -> dict:
    base = AgentDefinition(
        agent_id="hr-bot-1", name="HR Bot", purpose="p", audience="a", tone="t",
        prompt_sections=[PromptSection(id=i, title=i, text="text") for i in ("identity", "grounding", "refusals", "format")],
        knowledge=KnowledgeConfig(sources=[KnowledgeSource(doc_id="d", filename="f.txt", kind="txt", sha256="x")]),
        meta=GenerationMeta(factory_version=__version__),
    ).model_dump()
    base.update(over)
    return base


def test_definition_rejects_extra_fields_and_code():
    AgentDefinition.model_validate(_definition())
    with pytest.raises(ValidationError):
        AgentDefinition.model_validate(_definition(run_python="import os"))
    bad = _definition()
    bad["prompt_sections"][0]["text"] = "```python\nimport os\nos.system('rm -rf /')\n```"
    with pytest.raises(ValidationError, match="executable"):
        AgentDefinition.model_validate(bad)
    missing = _definition()
    missing["prompt_sections"] = [s for s in missing["prompt_sections"] if s["id"] != "grounding"]
    with pytest.raises(ValidationError, match="grounding"):
        AgentDefinition.model_validate(missing)
    over = _definition()
    over["knowledge"]["chunking"] = {"chunk_size": 300, "chunk_overlap": 400, "csv_rows_per_chunk": 1}
    with pytest.raises(ValidationError):
        AgentDefinition.model_validate(over)


def test_intake_caps_questions_at_five():
    qs = [{"id": f"q{i}", "question": f"Question number {i}?", "default_assumption": "none"} for i in range(9)]
    a = IntakeAnalysis(understood_purpose="p", audience_guess="a", questions=qs)
    assert len(a.questions) == 5


def _req(brief: str, topics: list[str], tools: list[str] = (), answers: list[ClarificationAnswer] = ()) -> Requirements:
    return Requirements(agent_name="Agent X", purpose="purpose text", scope="scope text", audience="a", tone="t",
                        must_answer_topics=topics, relevant_tools=[ToolNeed(tool_id=t, justification="because needed") for t in tools],
                        brief=brief, clarifications=list(answers))


def test_tool_gate_hr_gets_no_weather():
    req = _req("I need an assistant that answers HR policy questions for shore staff.", ["annual leave", "sick leave"], tools=["weather"])
    bindings, decisions = select_tools([{"tool_id": "weather", "justification": "nice to have"}], req, [])
    assert bindings == []
    w = next(d for d in decisions if d.tool_id == "weather")
    assert not w.attached and "vetoed" in w.reason


def test_tool_gate_procurement_gets_csv_and_calculator():
    csv = load_bytes("catalogue.csv", b"part_number,name,price\nPN-1,Pump,10\n")
    req = _req("Help procurement staff find ship spare parts in the catalogue and compare prices, including totals for a quantity.",
               ["part lookup", "price comparison"])
    bindings, decisions = select_tools([{"tool_id": "calculator", "justification": "totals"}], req, [csv])
    ids = {b.tool_id for b in bindings}
    assert ids == {"csv_lookup", "calculator"}
    assert next(b for b in bindings if b.tool_id == "csv_lookup").permissions.allowed_files == ["catalogue.csv"]
    assert not next(d for d in decisions if d.tool_id == "current_date").attached


def test_tool_gate_needs_csv_for_lookup_and_ignores_unregistered():
    req = _req("Look up parts in the catalogue", ["parts"])
    bindings, decisions = select_tools([{"tool_id": "csv_lookup", "justification": "x"}, {"tool_id": "shell", "justification": "x"}], req, [])
    assert bindings == []
    assert any(d.tool_id == "shell" and "not a registered tool" in d.reason for d in decisions)
    assert "no CSV" in next(d for d in decisions if d.tool_id == "csv_lookup").reason


def test_requester_answers_count_as_signals():
    ans = [ClarificationAnswer(question_id="q1", question="Need live info?", answer="yes, current weather at the port", source="requester")]
    req = _req("Assistant for port operations staff", ["berth rules"], answers=ans)
    bindings, _ = select_tools([{"tool_id": "weather", "justification": "port weather"}], req, [])
    assert [b.tool_id for b in bindings] == ["weather"]
