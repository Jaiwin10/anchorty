"""Undertow / Pre-flight hardening.

Uses the knowledge graph - before any evaluation - to make targeted, document-derived adjustments:
  * confirmed contradictions -> the conflicts section names each discrepancy and the rule for handling it;
  * conflicts the owner ruled on -> the ruling, in a field of its own that optimisation never edits;
  * look-alike passages      -> hybrid retrieval and an instruction to match exact item names/codes.
These are knowledge facts about the corpus, not answers to eval questions. Their effect is measured by an
ablation (same frozen eval set, with vs without hardening) when the run budget allows.
"""

from __future__ import annotations

from anchorty.optimization.optimizer import _set_section
from anchorty.schemas.agent import AgentDefinition
from anchorty.undertow.graph import KnowledgeGraph, statement
from anchorty.undertow.rulings import Ruling, instruction, settled
from anchorty.utils.text import truncate

DISCREPANCIES = "Known discrepancies between the documents (mention both values and their sources when asked):"
DISTRACTOR_RULE = (
    "Several passages look almost identical but describe different items, groups or versions. Before quoting a value, "
    "check that the passage matches the exact item name, code, category or group in the question."
)


def apply_preflight(definition: AgentDefinition, graph: KnowledgeGraph, rulings: dict[str, Ruling] | None = None) -> tuple[AgentDefinition, list[dict]]:
    d = definition.model_copy(deep=True)
    interventions: list[dict] = []
    decided = settled(graph, rulings or {})
    if decided:
        d.owner_rulings = [instruction(c, r) for c, r in decided]
        interventions.append({"type": "owner_ruling", "count": len(decided), "reason": "the owner decided which statement is right"})
    done = {c.key for c, _ in decided}
    conflicts = [c for c in graph.confirmed_conflicts() if c.key not in done][:6]
    if conflicts:
        lines = []
        for c in conflicts:
            vals = " vs ".join(f"'{truncate(statement(cl, c.kind), 40 if c.kind == 'value' else 160)}' ({cl.source})" for cl in c.claims[:3])
            if c.verdict == "superseded":
                vals += (f"; the documents mark {c.newer_source} as current: lead with its value and note the older one"
                         if c.newer_source else "; the documents differ by date or version: give both values with their dates")
            lines.append(f"- {truncate(c.subject, 60)} / {truncate(c.attribute, 40)}: {vals}")
        sec = d.section("conflicts")
        text = (sec.text + "\n" if sec else "") + DISCREPANCIES + "\n" + "\n".join(lines)
        _set_section(d, "conflicts", text)
        interventions.append({"type": "conflict_disclosure", "count": len(conflicts), "reason": "confirmed contradictions found by claim analysis"})
    if len(graph.distractors) >= 2:
        if d.knowledge.retrieval.mode != "hybrid":
            interventions.append({"type": "retrieval_mode", "before": d.knowledge.retrieval.mode, "after": "hybrid", "reason": "look-alike passages need exact-term matching"})
            d.knowledge.retrieval.mode = "hybrid"
        lr = d.section("learned_rules")
        if not lr or DISTRACTOR_RULE not in lr.text:
            _set_section(d, "learned_rules", ((lr.text + "\n") if lr else "") + DISTRACTOR_RULE)
            interventions.append({"type": "distractor_rule", "pairs": len(graph.distractors), "reason": "near-duplicate passages with different numbers"})
    if interventions:
        d.meta.change_summary = (d.meta.change_summary + " | undertow pre-flight hardening").strip(" |")
    return AgentDefinition.model_validate(d.model_dump()), interventions
