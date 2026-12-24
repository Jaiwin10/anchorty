"""Changing a finished agent: new files, rulings and corrections, tested against as much of the old test set as still holds.

A retest must show what the change did, so nothing else may move. The agent keeps its tuned instructions, and every old
test whose evidence is still in the files is asked again word for word. New tests are written only for new material.
"""

from __future__ import annotations

import re
import shutil
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel

from anchorty.document_processing.loaders import LoadedDocument
from anchorty.generator.tool_selection import select_tools
from anchorty.optimization.optimizer import _topic_of
from anchorty.retrieval import KnowledgeIndex, Retriever
from anchorty.schemas.agent import AgentDefinition, KnowledgeSource
from anchorty.schemas.evals import EvalCase, EvalSet
from anchorty.schemas.requirements import GroundingReport, Requirements
from anchorty.undertow.hardening import DISCREPANCIES
from anchorty.utils.jsonx import read_json, stable_hash, write_json
from anchorty.utils.text import fact_support, jaccard, quote_in_text, stems, truncate

if TYPE_CHECKING:
    from anchorty.pipeline.factory import Factory, Workspace

SUPPORT = 0.7
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")


# ------------------------------------------------------------- corrections
class Correction(BaseModel):
    """The owner said an answer was wrong. `quote` is where the files back the right one."""

    id: str
    question: str
    kind: Literal["answer", "decline"]
    expected: str = ""
    source: str = ""
    quote: str = ""


def load_corrections(path: Path) -> list[Correction]:
    return [Correction.model_validate(c) for c in read_json(path)] if path.exists() else []


def save_corrections(path: Path, items: list[Correction]) -> None:
    write_json(path, [c.model_dump() for c in items])


def find_evidence(question: str, answer: str, index: KnowledgeIndex) -> tuple[str, str] | None:
    """(source, verbatim quote) of the passage that backs `answer`, numbers included, or None if the files do not say it."""
    supported = [c for c in index.chunks if fact_support(answer, c.text) >= SUPPORT]
    if not supported:
        return None
    asked = stems(question)
    best = max(supported, key=lambda c: (fact_support(answer, c.text), len(asked & stems(c.text))))
    sentences = [s.strip() for s in _SENTENCE.split(best.text) if len(s.split()) >= 3] or [best.text]
    quote = max(sentences, key=lambda s: (fact_support(answer, s), len(stems(answer) & stems(s)), len(asked & stems(s))))
    return best.source, truncate(quote, 300).rstrip("…")


def new_correction(question: str, kind: Literal["answer", "decline"], expected: str, index: KnowledgeIndex) -> Correction | None:
    cid = f"k{uuid.uuid4().hex[:10]}"
    if kind == "decline":
        return Correction(id=cid, question=question, kind=kind)
    found = find_evidence(question, expected, index)
    return Correction(id=cid, question=question, kind=kind, expected=expected, source=found[0], quote=found[1]) if found else None


def _where(quote: str, index: KnowledgeIndex):  # noqa: ANN202
    return next((c for c in index.chunks if quote_in_text(quote, c.text)), None)


def add_corrections(eval_set: EvalSet, corrections: list[Correction], index: KnowledgeIndex) -> EvalSet:
    """The test set with the owner's corrections in it. One whose evidence has left the files is reported, not tested."""
    if not corrections:
        return eval_set
    cases, out_of_date, used = list(eval_set.cases), [], []
    for n, c in enumerate(corrections, start=1):
        base = {"case_id": f"C{n:02d}", "question": c.question, "generated_by": "owner's correction", "verification": {"correction_id": c.id}}
        if c.kind == "decline":
            case = EvalCase(**base, category="out_of_scope", subtype="must_refuse", expected_behavior="refuse",
                            answer_characteristics=f"Must decline politely. Topic: {truncate(c.question.rstrip('?.! '), 150)}.")
        else:
            chunk = _where(c.quote, index)
            if chunk is None:
                out_of_date.append(c.id)
                continue
            case = EvalCase(**base, category="answerable", subtype="single_doc", expected_behavior="answer", expected_facts=[c.expected],
                            expected_sources=[chunk.source], supporting_quotes=[c.quote], supporting_chunk_ids=[chunk.chunk_id])
        asked = stems(c.question)
        cases = [x for x in cases if x.verification.get("correction_id") or jaccard(asked, stems(x.question)) < 0.8]  # the owner's version wins
        cases.append(case)
        used.append(c.id)
    order = {"answerable": 0, "edge": 1, "out_of_scope": 2}
    cases.sort(key=lambda x: order[x.category])
    report = {**eval_set.generation_report, "accepted": len(cases), "corrections": {"used": used, "out_of_date": out_of_date}}
    return EvalSet(agent_id=eval_set.agent_id, cases=cases, generation_report=report, frozen_hash=stable_hash([x.model_dump() for x in cases]))


# --------------------------------------------------------------- old tests
def carry_tests(old: EvalSet, req: Requirements, grounding: GroundingReport, retriever: Retriever) -> list[EvalCase]:
    """The old tests that are still true of the new files, pointing at the passages where their evidence is now."""
    from anchorty.evaluation.generator import OUT_OF_SCOPE_MAX_SIM

    kept = []
    for case in old.cases:
        if case.verification.get("conflict_key") or case.verification.get("correction_id"):
            continue  # added again later, from the current conflicts and corrections
        if case.expected_behavior == "refuse":
            topic = _topic_of(case.answer_characteristics)
            if case.subtype == "must_refuse":
                still = not topic or not req.must_refuse_topics or any(jaccard(stems(topic), stems(t)) >= 0.5 for t in req.must_refuse_topics)
            else:
                covered = [t.topic for t in grounding.topics if t.status != "unsupported"]
                still = retriever.best_similarity(case.question)[0] < OUT_OF_SCOPE_MAX_SIM and not (
                    case.subtype == "unsupported_topic" and any(jaccard(stems(topic), stems(t)) >= 0.5 for t in covered))
            if still:
                kept.append(case)
            continue
        chunks = [_where(q, retriever.index) for q in case.supporting_quotes if q]
        if not chunks or not all(chunks):
            continue
        text = "\n".join(c.text for c in chunks)
        if all(fact_support(f, text) >= SUPPORT for f in case.expected_facts):
            kept.append(case.model_copy(update={"expected_sources": list(dict.fromkeys(c.source for c in chunks)),
                                                "supporting_chunk_ids": list(dict.fromkeys(c.chunk_id for c in chunks))}))
    return kept


# ---------------------------------------------------------- the agent itself
def carry_definition(old: AgentDefinition, req: Requirements, grounding: GroundingReport, docs: list[LoadedDocument]) -> AgentDefinition | None:
    """The tuned agent on the new files, or None if the change is large enough that it has to be written anew:
    what it must decline or which tools it needs is woven through its instructions."""
    ok = [d for d in docs if d.ok]
    if set(old.refusal_policy.unsupported_topics) != {*grounding.unsupported, *grounding.refusal_boundaries_added}:
        return None
    bindings, _ = select_tools([{"tool_id": b.tool_id, "justification": b.justification, "requirement_refs": b.requirement_refs} for b in old.tools], req, docs)
    if {b.tool_id for b in bindings} != {b.tool_id for b in old.tools}:
        return None
    d = old.model_copy(deep=True)
    d.version, d.owner_rulings, d.tools = 1, [], bindings
    d.knowledge.sources = [KnowledgeSource(doc_id=x.doc_id, filename=x.filename, kind=x.kind, sha256=x.sha256, chars=x.char_count) for x in ok]
    conflicts = d.section("conflicts")
    if conflicts and DISCREPANCIES in conflicts.text:  # found again from the new files, if they are still there
        conflicts.text = conflicts.text.split(DISCREPANCIES)[0].strip() or "If passages disagree, present each version with its source."
    d.meta.parent_version, d.meta.change_summary = old.version, "carried over from the previous version"
    return AgentDefinition.model_validate(d.model_dump())


def files_differ(definition: AgentDefinition, docs: list[LoadedDocument]) -> bool:
    return {s.sha256 for s in definition.knowledge.sources} != {d.sha256 for d in docs if d.ok}


def prepare_retest(factory: Factory, ws: Workspace, docs: list[LoadedDocument], run_id: str, build_run_id: str) -> None:
    """Set the build up so that `Factory.resume` tests the changed agent. Safe to repeat if it is interrupted."""
    from anchorty.pipeline.factory import FactoryError, load_artifact

    if not any(d.ok for d in docs):
        raise FactoryError("None of the documents could be read; nothing to build an agent from.")
    req = Requirements.model_validate(load_artifact(ws, "requirements.json"))
    raw_def, raw_tests = load_artifact(ws, "agent_definition.json"), load_artifact(ws, "eval_set.json")
    old = AgentDefinition.model_validate(raw_def) if raw_def else None
    if old is None or files_differ(old, docs):
        grounding = factory.assess_grounding(ws, docs, req, run_id)
    else:
        grounding = GroundingReport.model_validate(load_artifact(ws, "grounding_report.json"))

    ck = ws.checkpoints
    saved = ck.get("build_request") or {}
    options = saved.get("options") or {"tournament": False, "redteam": True, "ablation": False, "export_dir": None}
    from anchorty.pipeline.factory import BuildOptions

    inputs = factory._inputs_hash(ws, docs, req, grounding, BuildOptions(**{**options, "export_dir": None}))
    if old and (carried := carry_definition(old, req, grounding, docs)):
        report = load_artifact(ws, "generation_report.json") or {"tool_decisions": [], "parameter_adjustments": [], "injected_rules": [], "llm_draft": {}}
        ck.put("draft", {"definition": carried.model_dump(mode="json"), "report": report}, inputs)
    if raw_tests and old and files_differ(old, docs):
        known = {s.sha256 for s in old.knowledge.sources}
        tests = carry_tests(EvalSet.model_validate(raw_tests), req, grounding, Retriever(factory.analysis_index(ws, docs)))
        ck.put("carried_tests", {"cases": [c.model_dump(mode="json") for c in tests], "fresh_sources": [d.filename for d in docs if d.ok and d.sha256 not in known]}, inputs)
    ck.put("build_request", {"run_id": build_run_id, "options": options, "extra_tokens": 0})
    shutil.rmtree(ws.artifact("eval_results"), ignore_errors=True)  # results of the previous version live on in its own folder
    for name in ("scorecard.json", "quality_report.md", "run_halt.json", "undertow/redteam.json"):
        ws.artifact(*name.split("/")).unlink(missing_ok=True)
