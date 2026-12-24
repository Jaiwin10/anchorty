"""Rulings: what the agent's owner decided about documents that disagree.

Undertow can prove that two documents conflict, not which one is right. The owner can say so. A ruling becomes a
standing instruction in its own field of the definition, where no later prompt edit can touch it, and the test set
is brought in line with it: tests that expect the overruled statement are dropped and the conflict is tested against
the chosen one. Without a ruling nothing waits: the agent keeps showing both sides with their sources.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from anchorty.schemas.evals import EvalCase, EvalSet
from anchorty.undertow.graph import Claim, Conflict, KnowledgeGraph, modality, statement
from anchorty.utils.jsonx import read_json, stable_hash, write_json
from anchorty.utils.text import normalize, numbers, stems, truncate

Choice = Literal["source", "both", "skip"]


class Ruling(BaseModel):
    conflict_key: str
    choice: Choice
    source: str = ""  # the winning statement; claim ids change between builds, the quoted words do not
    quote: str = ""

    def winner(self, c: Conflict) -> Claim | None:
        if self.choice != "source":
            return None
        return next((cl for cl in c.claims if (cl.source, normalize(cl.quote)) == (self.source, normalize(self.quote))), None)


def load_rulings(path: Path) -> dict[str, Ruling]:
    return {k: Ruling.model_validate(v) for k, v in read_json(path).items()} if path.exists() else {}


def save_ruling(path: Path, conflict: Conflict, choice: Choice, claim_id: str = "") -> Ruling:
    winner = next((cl for cl in conflict.claims if cl.claim_id == claim_id), None)
    if choice == "source" and winner is None:
        raise ValueError(f"Choose one of the conflicting statements: {[cl.claim_id for cl in conflict.claims]}")
    ruling = Ruling(conflict_key=conflict.key, choice=choice, source=winner.source if winner else "", quote=winner.quote if winner else "")
    write_json(path, {k: r.model_dump() for k, r in {**load_rulings(path), conflict.key: ruling}.items()})
    return ruling


def settled(graph: KnowledgeGraph, rulings: dict[str, Ruling]) -> list[tuple[Conflict, Ruling]]:
    """Conflicts the owner has actually decided. A skipped one is treated like an unanswered one."""
    return [(c, r) for c in graph.conflicts if (r := rulings.get(c.key)) and (r.choice == "both" or r.winner(c))]


def overruled(graph: KnowledgeGraph, rulings: dict[str, Ruling]) -> list[tuple[Claim, Claim, Conflict]]:
    """(losing claim, winning claim, conflict) for every ruling that picked a side."""
    return [(cl, w, c) for c, r in settled(graph, rulings) if (w := r.winner(c)) for cl in c.claims if cl is not w]


def instruction(c: Conflict, r: Ruling) -> str:
    about = f"{truncate(c.subject, 60)} / {truncate(c.attribute, 40)}"
    said = {cl.claim_id: f"'{truncate(statement(cl, c.kind), 200)}' ({cl.source})" for cl in c.claims}
    winner = r.winner(c)
    if winner is None:
        return f"{about}: both statements are correct and apply in different situations: {' and '.join(said.values())}. Give both and say when each applies."
    losers = " and ".join(v for k, v in said.items() if k != winner.claim_id)
    return f"{about}: the correct statement is {said[winner.claim_id]}. {losers} is wrong or out of date: never give it as the answer."


def _repeats(text: str, claim: Claim, kind: str, other: Claim) -> bool:
    """Does `text` say what the overruled claim says, rather than what the winning one says?"""
    if kind == "value":
        return bool(numbers(text) & (claim.nums - other.nums))
    words = stems(claim.quote)
    return modality(text) == modality(claim.quote) and len(words & stems(text)) >= 0.6 * max(1, len(words))


def _expects_overruled(case: EvalCase, claim: Claim, winner: Claim, kind: str) -> bool:
    about_it = claim.chunk_id in case.supporting_chunk_ids or any(
        len(stems(q) & stems(claim.quote)) >= 0.6 * max(1, len(stems(claim.quote))) for q in case.supporting_quotes)
    return about_it and claim.source in case.expected_sources and any(_repeats(f, claim, kind, winner) for f in case.expected_facts)


def conflict_case(c: Conflict, r: Ruling | None = None) -> EvalCase:
    winner = r.winner(c) if r else None
    claims = [winner] if winner else c.claims
    return EvalCase(
        case_id="", category="edge", subtype="conflict", question=c.user_question, expected_behavior="answer",
        expected_facts=[statement(cl, c.kind) for cl in claims][:3], expected_sources=list(dict.fromkeys(cl.source for cl in claims)),
        supporting_quotes=[cl.quote for cl in claims], supporting_chunk_ids=[cl.chunk_id for cl in claims],
        answer_characteristics="Must give the statement the owner ruled correct." if winner else "Should present both documented statements with their sources.",
        generated_by="undertow_conflict_prompt (graph-derived, quotes verified)", verification={"conflict_key": c.key},
    )


def can_be_asked(c: Conflict) -> bool:
    return len(c.user_question.split()) >= 4


def align_tests(eval_set: EvalSet, graph: KnowledgeGraph, rulings: dict[str, Ruling]) -> EvalSet:
    """The generated test set with the owner's rulings applied, frozen under its own hash. No rulings: unchanged."""
    decided = settled(graph, rulings)
    if not decided:
        return eval_set
    keys = {c.key for c, _ in decided}
    losing = overruled(graph, rulings)
    kept, dropped = [], []
    for case in eval_set.cases:
        if case.verification.get("conflict_key") in keys:
            continue  # rewritten below
        (dropped if any(_expects_overruled(case, cl, w, c.kind) for cl, w, c in losing) else kept).append(case)
    n = max((int(c.case_id[1:]) for c in eval_set.cases if c.case_id.startswith("E")), default=0)
    for c, r in decided:
        if can_be_asked(c):
            n += 1
            kept.append(conflict_case(c, r).model_copy(update={"case_id": f"E{n:02d}"}))
    order = {"answerable": 0, "edge": 1, "out_of_scope": 2}
    kept.sort(key=lambda c: order[c.category])
    report = {**eval_set.generation_report, "accepted": len(kept),
              "rulings": {"applied": len(decided), "dropped_tests": [{"case_id": c.case_id, "question": c.question} for c in dropped]}}
    return EvalSet(agent_id=eval_set.agent_id, cases=kept, generation_report=report, frozen_hash=stable_hash([c.model_dump() for c in kept]))
