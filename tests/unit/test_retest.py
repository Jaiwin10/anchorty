"""A retest changes only what the owner changed: old tests that still hold are asked again, word for word."""

from __future__ import annotations

import pytest

from anchorty.document_processing.loaders import load_folder
from anchorty.pipeline import BuildOptions, Factory
from anchorty.pipeline.retest import (
    Correction,
    find_evidence,
    new_correction,
    prepare_retest,
    save_corrections,
)
from anchorty.utils.jsonx import read_json

BRIEF = "I need an assistant that answers HR policy questions for shore staff."


@pytest.fixture
def built(settings, store, sim_client, hr_docs):  # noqa: ANN001, ANN201
    f = Factory(settings=settings, store=store, client=sim_client)
    res = f.forge(BRIEF, hr_docs, BuildOptions(tournament=False))
    return f, f.workspace(res.agent_id)


def _retest(f, ws):  # noqa: ANN001, ANN202
    prepare_retest(f, ws, load_folder(ws.documents_dir), "run-prep", f.store.start_run("build", ws.agent_id))
    prepare_retest(f, ws, load_folder(ws.documents_dir), "run-prep", f.store.start_run("build", ws.agent_id))  # a worker that died repeats it
    assert f.resume(ws.agent_id).status == "succeeded"
    return read_json(ws.artifact("eval_set.json"))


def _by_question(tests: dict) -> dict:
    return {c["question"]: c for c in tests["cases"]}


def test_changed_and_new_files(built, sim_client):
    f, ws = built
    before = _by_question(read_json(ws.artifact("eval_set.json")))
    allowances = [q for q, c in before.items() if "allowances.csv" in c["expected_sources"]]
    assert allowances, "the scenario needs tests about the file that goes away"
    (ws.documents_dir / "allowances.csv").unlink()
    (ws.documents_dir / "travel.txt").write_text(
        "TRAVEL RULES\n\nFlights longer than 6 hours may be booked in premium economy when the head of department has approved the trip in writing.\n\n"
        "Hotel costs are refunded up to 180 dollars per night, and receipts must be handed in within 14 days after returning from the trip.")
    after = _by_question(_retest(f, ws))
    assert not set(allowances) & set(after)
    assert any("travel.txt" in c["expected_sources"] for q, c in after.items() if q not in before)
    carried = set(before) & set(after)
    assert len(carried) >= 12 and all(after[q]["case_id"] == before[q]["case_id"] for q in carried if before[q]["subtype"] != "conflict")
    ids = [c["case_id"] for c in after.values()]
    assert len(ids) == len(set(ids))
    d = read_json(ws.artifact("agent_definition.json"))
    assert {s["filename"] for s in d["knowledge"]["sources"]} == {"leave_policy.txt", "employee_handbook.md", "travel.txt"}


def test_unchanged_files_keep_the_whole_test_set_and_the_tuned_agent(built, sim_client):
    f, ws = built
    old_tests, old_def = read_json(ws.artifact("eval_set.json")), read_json(ws.artifact("agent_definition.json"))
    save_corrections(ws.corrections_path, [Correction(id="k1", question="When exactly do salaries arrive on my account?", kind="answer",
                                                      expected="on the 25th day of each month", source="employee_handbook.md",
                                                      quote="Salaries are paid on the 25th day of each month by bank transfer."),
                                           Correction(id="k2", question="Can you predict my bonus?", kind="decline")])
    n = len(sim_client.provider("fake").calls)
    new = _retest(f, ws)
    prompts = [c["prompt"] for c in sim_client.provider("fake").calls[n:]]
    assert not any("agent architect" in p or "writing test questions" in p or "groundability auditor" in p for p in prompts)
    added = [c for c in new["cases"] if c["verification"].get("correction_id")]
    assert [(c["case_id"], c["expected_behavior"]) for c in added] == [("C01", "answer"), ("C02", "refuse")]
    assert {c["question"] for c in old_tests["cases"]} <= {c["question"] for c in new["cases"]}
    kept = {s["id"]: s["text"] for s in read_json(ws.artifact("agent_definition.json"))["prompt_sections"]}
    for s in old_def["prompt_sections"]:
        if s["id"] not in ("conflicts", "learned_rules", "refusals", "scope", "grounding"):
            assert kept[s["id"]] == s["text"]
    assert kept["conflicts"].count("Known discrepancies") == 1  # not stacked up with every retest


def test_correction_whose_evidence_left_is_reported_not_failed(built):
    f, ws = built
    save_corrections(ws.corrections_path, [Correction(id="k9", question="How much is the travel allowance?", kind="answer", expected="350 monthly",
                                                      source="allowances.csv", quote="allowance: Travel allowance; amount_usd: 350; frequency: monthly")])
    (ws.documents_dir / "allowances.csv").unlink()
    new = _retest(f, ws)
    assert new["generation_report"]["corrections"] == {"used": [], "out_of_date": ["k9"]}


def test_evidence_must_be_in_the_files(built):
    f, ws = built
    idx = f.analysis_index(ws, load_folder(ws.documents_dir))
    source, quote = find_evidence("How long is parental leave?", "16 weeks of paid parental leave", idx)
    assert source == "employee_handbook.md" and "16 weeks" in quote
    assert find_evidence("How long is parental leave?", "18 weeks of paid parental leave", idx) is None
    assert new_correction("How long is parental leave?", "answer", "Yes", idx) is None
    assert new_correction("Who will win?", "decline", "", idx).kind == "decline"
