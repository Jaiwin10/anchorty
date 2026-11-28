"""Undertow conflict adjudication must not explain a contradiction away with a context the documents never state.

Regression from the HR demo: the handbook says "Annual leave 22 working days per year", the leave policy says
"Shore staff are entitled to 24 working days". The adjudicator ruled 'different_context', inventing a "general
employee population" for the handbook figure, so the agent was never warned about the conflict.
"""

from __future__ import annotations

import json

from anchorty.llm.client import LLMClient
from anchorty.llm.fake import FakeProvider
from anchorty.undertow.graph import Claim, Conflict, adjudicate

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


def test_contradiction_verdict_needs_no_proof(settings, store):
    c, passages = _conflict(POLICY, "24 working days")
    adjudicate([c], _client(settings, store, {"verdict": "contradiction"}), passages)
    assert c.verdict == "contradiction" and not c.downgraded
