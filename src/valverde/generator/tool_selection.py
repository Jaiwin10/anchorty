"""Dynamic tool selection with a deterministic evidence gate.

The LLM (and the requirements stage) may *propose* tools, but a tool is only attached when the requester's
own words (brief, clarification answers, requested topics) contain a selection signal for it, and its
structural preconditions hold (e.g. csv_lookup needs a CSV knowledge file). Every decision is logged, so an
HR agent can never quietly receive a weather tool.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from valverde.document_processing.loaders import LoadedDocument
from valverde.schemas.agent import ToolBinding, ToolPermissions
from valverde.schemas.requirements import Requirements
from valverde.tools.registry import ToolSpec, default_permissions, load_registry
from valverde.utils.text import normalize


@dataclass
class ToolDecision:
    tool_id: str
    attached: bool
    proposed_by: list[str] = field(default_factory=list)
    signals_found: list[str] = field(default_factory=list)
    reason: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def requester_text(req: Requirements) -> str:
    """Only human-originated text counts as evidence of need (not LLM-written justifications)."""
    parts = [req.brief, *req.must_answer_topics, *req.capabilities]
    parts += [a.answer for a in req.clarifications if a.source == "requester"]  # interviewer questions are LLM text: not evidence
    return normalize(" ".join(parts))


def find_signals(spec: ToolSpec, text: str) -> list[str]:
    found = []
    for s in spec.selection_signals:
        if re.search(rf"(?<![a-z0-9]){re.escape(normalize(s))}(?![a-z0-9])", text):
            found.append(s)
    return found


def select_tools(
    llm_choices: list[dict], req: Requirements, docs: list[LoadedDocument]
) -> tuple[list[ToolBinding], list[ToolDecision]]:
    registry = load_registry()
    text = requester_text(req)
    csv_files = [d.filename for d in docs if d.ok and d.kind == "csv"]

    proposals: dict[str, dict] = {}
    for c in llm_choices:
        tid = str(c.get("tool_id", "")).strip()
        if tid:
            p = proposals.setdefault(tid, {"by": [], "justification": "", "refs": []})
            p["by"].append("generator")
            p["justification"] = p["justification"] or str(c.get("justification", ""))
            p["refs"] = list(c.get("requirement_refs", []) or [])
    for need in req.relevant_tools:
        p = proposals.setdefault(need.tool_id, {"by": [], "justification": "", "refs": []})
        p["by"].append("requirements")
        p["justification"] = p["justification"] or need.justification
    if csv_files and "csv_lookup" not in proposals and find_signals(registry["csv_lookup"], text):
        proposals["csv_lookup"] = {"by": ["structural (CSV knowledge present)"], "justification": "", "refs": []}

    bindings: list[ToolBinding] = []
    decisions: list[ToolDecision] = []
    for tid, spec in registry.items():
        prop = proposals.get(tid)
        signals = find_signals(spec, text)
        if prop is None:
            decisions.append(ToolDecision(tid, False, [], signals, "not proposed"))
            continue
        if spec.requires_csv_knowledge and not csv_files:
            decisions.append(ToolDecision(tid, False, prop["by"], signals, "vetoed: no CSV knowledge file to look up"))
            continue
        if not signals:
            decisions.append(
                ToolDecision(tid, False, prop["by"], signals, "vetoed: nothing in the requester's brief, answers or topics indicates this tool is needed")
            )
            continue
        justification = (prop["justification"] or f"Requester asked for: {', '.join(signals)}").strip()
        perms = default_permissions(spec, csv_files)
        bindings.append(
            ToolBinding(
                tool_id=tid,
                justification=justification[:500] if len(justification) >= 5 else f"needed for {signals[0]}",
                requirement_refs=[r for r in prop["refs"] if isinstance(r, str)][:5] or signals[:3],
                permissions=ToolPermissions(**perms),
            )
        )
        decisions.append(ToolDecision(tid, True, prop["by"], signals, "attached: proposal confirmed by requester signals"))
    for tid, prop in proposals.items():
        if tid not in registry:
            decisions.append(ToolDecision(tid, False, prop["by"], [], "rejected: not a registered tool"))
    return bindings, decisions
