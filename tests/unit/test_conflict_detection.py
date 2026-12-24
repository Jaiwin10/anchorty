"""Undertow reads the whole knowledge base and notices opposite rules, not only different numbers."""

from __future__ import annotations

import pytest

from anchorty.document_processing.loaders import load_bytes
from anchorty.llm import RunContext, run_scope
from anchorty.retrieval import KnowledgeIndex
from anchorty.schemas.agent import ChunkingConfig, EmbeddingConfig
from anchorty.undertow.graph import Claim, build_graph, find_conflict_candidates, modality


@pytest.mark.parametrize(("text", "expected"), [
    ("Manager approval is required for remote work.", "required"),
    ("Manager approval is not required for remote work.", "optional"),
    ("No manager approval is needed.", "optional"),
    ("Remote work is optional.", "optional"),
    ("Staff must not share passwords.", "forbidden"),
    ("Alcohol is no longer reimbursed.", "forbidden"),
    ("Contractors may not book business class.", "forbidden"),
    ("Contractors may book business class.", "allowed"),
    ("The office opens on Monday.", None),
])
def test_modality(text, expected):
    assert modality(text) == expected


def _claim(i: int, source: str, quote: str, subject: str = "manager approval for remote work", attribute: str = "requirement") -> Claim:
    return Claim(claim_id=f"c{i}", chunk_id=f"{source}#c{i}", source=source, subject=subject, attribute=attribute, value=modality(quote) or quote, quote=quote)


def test_opposite_rules_are_candidates_and_agreeing_rules_are_not():
    must = _claim(0, "policy.pdf", "Manager approval is required for remote work.")
    optional = _claim(1, "faq.md", "Manager approval is not required for remote work.")
    also_must = _claim(2, "guide.md", "You must have manager approval for remote work.")
    found = find_conflict_candidates([must, optional, also_must])
    assert {frozenset(c.sources) for c in found} == {frozenset(("policy.pdf", "faq.md")), frozenset(("faq.md", "guide.md"))}
    assert all(c.kind == "rule" for c in found)


def test_rules_about_different_subjects_do_not_clash():
    a = _claim(0, "a.md", "Alcohol is not reimbursed.", subject="alcohol", attribute="reimbursement")
    b = _claim(1, "b.md", "Taxi rides are reimbursed.", subject="taxi rides", attribute="reimbursement")
    assert find_conflict_candidates([a, b]) == []


def test_overlapping_passages_report_one_conflict_with_a_stable_key():
    a = _claim(0, "policy.pdf", "Shore staff receive 24 days.", "annual leave", "entitlement")
    repeat = a.model_copy(update={"claim_id": "c1", "chunk_id": "policy.pdf#c9"})
    b = _claim(2, "handbook.pdf", "Shore staff receive 22 days.", "annual leave", "entitlement")
    for c in (a, repeat, b):
        c.value = c.quote
    [found] = find_conflict_candidates([a, repeat, b])
    [again] = find_conflict_candidates([b, repeat])
    assert found.kind == "value" and found.key == again.key


def test_one_fact_labelled_two_ways_is_still_compared():
    # claims exactly as a live model extracted them from the HR demo: the planted 22 vs 24 days was missed
    def claim(i, source, subject, attribute, value):  # noqa: ANN001, ANN202
        return Claim(claim_id=f"c{i}", chunk_id=f"{source}#c{i}", source=source, subject=subject, attribute=attribute, value=value, quote=value)

    found = find_conflict_candidates([
        claim(0, "handbook.pdf", "annual leave", "entitlement", "22 working days per year"),
        claim(1, "policy.pdf", "shore staff", "annual leave entitlement", "24 working days"),
        claim(2, "policy.pdf", "annual leave", "accrual rate", "2 working days per completed month"),
        claim(3, "handbook.pdf", "paternity leave", "entitlement", "10 working days"),
        claim(4, "policy.pdf", "annual leave during probation", "maximum limit", "5 days")])
    assert [[cl.claim_id for cl in c.claims] for c in found] == [["c0", "c1"]]


def test_thousands_of_table_rows_stay_fast():
    rows = [Claim(claim_id=f"c{i}", chunk_id=f"x#r{i}", source=f"list{i % 2}.csv", subject=f"P-{i // 2} pump", attribute="price",
                  value=str(100 + i % 2 * (i % 1000 == 1)), quote="", origin="csv") for i in range(8000)]
    assert len(find_conflict_candidates(rows)) == 8


def _index(texts: dict[str, str]) -> KnowledgeIndex:
    docs = [load_bytes(n, t.encode()) for n, t in texts.items()]
    return KnowledgeIndex.build(docs, ChunkingConfig(chunk_size=200, chunk_overlap=0), EmbeddingConfig(embedder="hashing", backend="numpy"), None)


def test_every_passage_is_read_and_a_late_wording_conflict_is_found(sim_client):
    filler = "\n\n".join(f"Section {i}. " + "The archive room holds historic paper records for reference and general background reading. " * 2 for i in range(60))
    idx = _index({"policy.md": filler + "\n\nManager approval requests are mandatory before any remote work begins.",
                  "faq.md": "Manager approval requests are optional before any remote work begins."})
    g = build_graph(idx, sim_client, workers=4)
    assert g.stats["passages_total"] > 36 and g.stats["passages_analysed"] == g.stats["passages_total"]
    [c] = g.confirmed_conflicts()
    assert c.kind == "rule" and set(c.sources) == {"policy.md", "faq.md"}
    assert "mandatory" in g.risk_summary() and "optional" in g.risk_summary()


def test_token_limit_stops_reading_and_says_so(sim_client):
    idx = _index({"a.md": "\n\n".join(f"Rule {i}: staff in unit {i} must file form {i} within {i + 2} days of the event taking place, using the shared portal and "
                                      "attaching every supporting record that the unit manager asks for." for i in range(40))})
    with run_scope(RunContext()):
        g = build_graph(idx, sim_client, token_limit=1)
    assert 0 < g.stats["passages_analysed"] < g.stats["passages_total"]


def test_table_rows_are_named_by_their_id_not_by_a_note_with_a_number():
    from anchorty.undertow.graph import _csv_claims, _names_an_id

    assert all(_names_an_id(c) for c in ("Part No", "part_no", "PartNo", "partno", "item_id", "ID", "SKU", "partNumber", "Order Number", "code"))
    assert not any(_names_an_id(c) for c in ("Notes", "Normal price", "Width", "Paid", "Department", "Nominal size", "Decoded"))
    docs = [load_bytes("parts.csv", b"Notes,Part No,Price\nships in 3 days,PN-77,12\n")]
    idx = KnowledgeIndex.build(docs, ChunkingConfig(), EmbeddingConfig(embedder="hashing", backend="numpy"), None)
    assert {c.subject for c in _csv_claims(idx)} == {"PN-77"}


def test_a_long_rule_keeps_the_word_that_turns_it_around(sim_client):
    rule = "Remote work from another country " + "during school holidays or family visits " * 10 + "is not allowed."
    idx = KnowledgeIndex.build([load_bytes("a.md", rule.encode())], ChunkingConfig(chunk_size=900, chunk_overlap=0), EmbeddingConfig(embedder="hashing", backend="numpy"), None)
    [claim] = build_graph(idx, sim_client).claims
    assert len(rule) > 300 and modality(claim.quote) == "forbidden"
