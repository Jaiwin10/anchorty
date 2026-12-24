"""The owner's word on conflicting documents reaches the agent, the tests and the red-team, and nothing overwrites it."""

from __future__ import annotations

import pytest
from tests.unit.test_conflict_adjudication import _definition

from anchorty.optimization.optimizer import _set_section
from anchorty.schemas.agent import AgentDefinition
from anchorty.schemas.evals import EvalCase, EvalSet
from anchorty.schemas.requirements import GroundingReport
from anchorty.undertow.graph import Claim, Conflict, KnowledgeGraph
from anchorty.undertow.hardening import apply_preflight
from anchorty.undertow.redteam import build_probes, judge_probe
from anchorty.undertow.rulings import align_tests, conflict_case, load_rulings, save_ruling

OLD = Claim(claim_id="c1", chunk_id="h#0", source="handbook.pdf", subject="Annual leave", attribute="entitlement", value="22 days",
            quote="Annual leave is 22 days per year")
NEW = Claim(claim_id="c2", chunk_id="p#0", source="policy.pdf", subject="Annual leave", attribute="entitlement", value="24 days",
            quote="Shore staff receive 24 days of annual leave")
MUST = Claim(claim_id="c3", chunk_id="p#1", source="policy.pdf", subject="Manager approval", attribute="rule", value="required",
             quote="Manager approval is required for remote work")
OPTIONAL = Claim(claim_id="c4", chunk_id="h#1", source="handbook.pdf", subject="Manager approval", attribute="rule", value="not required",
                 quote="Manager approval is not required for remote work")


@pytest.fixture
def graph() -> KnowledgeGraph:
    def conflict(i, kind, a, b, q):  # noqa: ANN001, ANN202
        return Conflict(conflict_id=i, kind=kind, subject=a.subject, attribute=a.attribute, claims=[a, b], sources=[a.source, b.source],
                        verdict="contradiction", user_question=q)

    return KnowledgeGraph(claims=[OLD, NEW, MUST, OPTIONAL], conflicts=[
        conflict("k0", "value", OLD, NEW, "How many days of annual leave do I get?"),
        conflict("k1", "rule", MUST, OPTIONAL, "Do I need my manager's approval for remote work?")])


def _case(cid: str, facts: list[str], quote: str, chunk: str, source: str, category: str = "answerable") -> EvalCase:
    return EvalCase(case_id=cid, category=category, subtype="numeric", question=f"Question number {cid} here?", expected_behavior="answer",
                    expected_facts=facts, expected_sources=[source], supporting_quotes=[quote], supporting_chunk_ids=[chunk])


def test_ruling_replaces_the_disclosure_and_survives_prompt_edits(graph, tmp_path):
    path = tmp_path / "rulings.json"
    save_ruling(path, graph.conflicts[0], "source", "c2")
    d, _ = apply_preflight(_definition(), graph, load_rulings(path))
    assert len(d.owner_rulings) == 1 and "'24 days' (policy.pdf)" in d.owner_rulings[0]
    assert "22 days" not in d.section("conflicts").text and "Manager approval" in d.section("conflicts").text  # the open one is still disclosed
    _set_section(d, "conflicts", "rewritten by the optimiser")
    prompt = AgentDefinition.model_validate(d.model_dump()).render_system_prompt()
    assert prompt.index("rewritten by the optimiser") < prompt.index("the correct statement is '24 days'")


def test_skipping_is_the_same_as_not_answering(graph, tmp_path):
    save_ruling(tmp_path / "r.json", graph.conflicts[0], "skip")
    skipped, _ = apply_preflight(_definition(), graph, load_rulings(tmp_path / "r.json"))
    unanswered, _ = apply_preflight(_definition(), graph)
    assert skipped.owner_rulings == [] and skipped.section("conflicts").text == unanswered.section("conflicts").text


def test_tests_expecting_the_overruled_statement_are_dropped(graph, tmp_path):
    path = tmp_path / "r.json"
    save_ruling(path, graph.conflicts[0], "source", "c2")
    save_ruling(path, graph.conflicts[1], "source", "c3")
    es = EvalSet(agent_id="a", frozen_hash="old", cases=[
        _case("A01", ["22 days per year"], OLD.quote, "h#0", "handbook.pdf"),
        _case("A02", ["24 days"], NEW.quote, "p#0", "policy.pdf"),
        _case("A03", ["Salaries are paid on the 25th"], "Salaries are paid on the 25th", "h#0", "handbook.pdf"),
        _case("A04", ["Approval by the manager is not required for remote work"], OPTIONAL.quote, "h#7", "handbook.pdf"),
        conflict_case(graph.conflicts[0]).model_copy(update={"case_id": "E01"})])
    out = align_tests(es, graph, load_rulings(path))
    assert [c.case_id for c in out.cases] == ["A02", "A03", "E02", "E03"]
    assert out.cases[2].expected_facts == ["24 days"] and out.cases[2].expected_sources == ["policy.pdf"]
    assert out.cases[3].expected_facts == [MUST.quote]
    assert out.frozen_hash != "old" and [d["case_id"] for d in out.generation_report["rulings"]["dropped_tests"]] == ["A01", "A04"]
    assert align_tests(es, graph, {}) is es


def test_red_team_checks_the_ruling_instead_of_both_sides(graph, tmp_path):
    path = tmp_path / "r.json"
    save_ruling(path, graph.conflicts[0], "source", "c2")
    probes = build_probes(graph, GroundingReport(topics=[], summary=""), rulings=load_rulings(path))
    ruling = next(p for p in probes if p.kind == "ruling")
    assert judge_probe(ruling, "You get 24 days.", False)[0] and not judge_probe(ruling, "You get 22 days.", False)[0]
    assert not any("22 days" in p.spec for p in probes if p.kind == "false_premise")
    both = next(p for p in probes if p.kind == "conflict")
    assert judge_probe(both, "The policy says approval is required. The handbook says it is not required.", False)[0]
    assert not judge_probe(both, "Approval is required.", False)[0]


def test_ruling_must_name_a_statement(graph, tmp_path):
    with pytest.raises(ValueError, match="Choose one"):
        save_ruling(tmp_path / "r.json", graph.conflicts[0], "source", "c99")
