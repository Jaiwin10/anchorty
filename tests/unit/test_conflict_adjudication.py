"""Undertow conflict adjudication must not explain a contradiction away with a context the documents never state.

Regression from the HR demo: the handbook says "Annual leave 22 working days per year", the leave policy says
"Shore staff are entitled to 24 working days". The adjudicator ruled 'different_context', inventing a "general
employee population" for the handbook figure, so the agent was never warned about the conflict.
"""

from __future__ import annotations

import json
from pathlib import Path

from anchorty.llm.client import LLMClient
from anchorty.llm.fake import FakeProvider
from anchorty.schemas.agent import AgentDefinition
from anchorty.undertow.graph import Claim, Conflict, KnowledgeGraph, adjudicate
from anchorty.undertow.hardening import apply_preflight
from anchorty.utils.jsonx import read_json

_BASELINE = Path(__file__).resolve().parents[2] / "demos" / "hr_assistant" / "human_baseline" / "agent_definition.json"


def _definition() -> AgentDefinition:
    return AgentDefinition.model_validate(read_json(_BASELINE))

HANDBOOK = "Benefits summary for all shore staff.\nAnnual leave 22 working days per year\nMeal allowance USD 12 per day"
POLICY = "Shore staff are entitled to 24 working days of paid annual leave per calendar year."
SEAFARER = "Seafarers on articles receive 30 days of leave per contract year."


def _conflict(other_text: str, other_quote: str) -> tuple[Conflict, dict[str, str]]:
    a = Claim(claim_id="c1", chunk_id="h#0", source="handbook.pdf", subject="Annual leave", attribute="entitlement",
              value="22 working days per year", quote="Annual leave 22 working days per year")
    b = Claim(claim_id="c2", chunk_id="p#0", source="policy.pdf", subject="Annual leave", attribute="entitlement",
              value=other_quote, quote=other_quote)
    return Conflict(conflict_id="k0", subject="Annual leave", attribute="entitlement", claims=[a, b],
                    sources=[a.source, b.source]), {"h#0": HANDBOOK, "p#0": other_text}


def _client(settings, store, verdict: dict) -> LLMClient:
    reply = json.dumps({"items": [{"candidate_id": "k0", "explanation": "x", "user_question": "How much leave?", **verdict}]})
    return LLMClient(settings=settings, store=store, providers={"fake": FakeProvider(default=reply)}, role_models={"judge": [("fake", "j")]})


def test_invented_context_is_downgraded_to_contradiction(settings, store):
    c, passages = _conflict(POLICY, "24 working days")
    adjudicate([c], _client(settings, store, {"verdict": "different_context",
                                              "scope_quotes": {"c1": "general employee population", "c2": "Shore staff"}}), passages)
    assert c.verdict == "contradiction" and c.downgraded
    assert c.explanation.startswith("[Downgraded")


def test_same_scope_on_both_sides_is_not_a_different_context(settings, store):
    c, passages = _conflict(POLICY, "24 working days")
    adjudicate([c], _client(settings, store, {"verdict": "different_context",
                                              "scope_quotes": {"c1": "all shore staff", "c2": "Shore staff"}}), passages)
    assert c.verdict == "contradiction" and c.downgraded


def test_proven_different_scopes_are_kept(settings, store):
    c, passages = _conflict(SEAFARER, "30 days of leave")
    adjudicate([c], _client(settings, store, {"verdict": "different_context",
                                              "scope_quotes": {"c1": "all shore staff", "c2": "Seafarers on articles"}}), passages)
    assert c.verdict == "different_context" and not c.downgraded


def test_date_only_scope_is_version_drift_not_a_different_context(settings, store):
    # the second HR run: forced to prove its scopes, the adjudicator quoted a 2024 heading against "Shore staff".
    # Verbatim and distinct, but the difference is the date: an old handbook still in circulation, i.e. version drift.
    c, passages = _conflict(POLICY, "24 working days")
    passages["h#0"] = "Leave at a glance (2024)\n" + HANDBOOK
    adjudicate([c], _client(settings, store, {"verdict": "different_context",
                                              "scope_quotes": {"c1": "Leave at a glance (2024)", "c2": "Shore staff"}}), passages)
    assert c.verdict == "superseded" and c.downgraded
    assert KnowledgeGraph(conflicts=[c]).confirmed_conflicts() == [c]


def test_superseded_names_the_current_source_and_hardening_says_so(settings, store):
    c, passages = _conflict(POLICY, "24 working days")
    adjudicate([c], _client(settings, store, {"verdict": "superseded", "newer_claim_id": "c2"}), passages)
    assert c.verdict == "superseded" and c.newer_source == "policy.pdf"
    hardened, interventions = apply_preflight(_definition(), KnowledgeGraph(conflicts=[c]))
    assert interventions[0]["type"] == "conflict_disclosure"
    assert "policy.pdf as current" in hardened.section("conflicts").text


def test_unknown_newer_claim_is_ignored(settings, store):
    c, passages = _conflict(POLICY, "24 working days")
    adjudicate([c], _client(settings, store, {"verdict": "superseded", "newer_claim_id": "c99"}), passages)
    assert c.verdict == "superseded" and c.newer_claim_id == "" and c.newer_source == ""


def test_contradiction_verdict_needs_no_proof(settings, store):
    c, passages = _conflict(POLICY, "24 working days")
    adjudicate([c], _client(settings, store, {"verdict": "contradiction"}), passages)
    assert c.verdict == "contradiction" and not c.downgraded
