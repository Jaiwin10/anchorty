"""Judge calibration probes: measure the judge's known failure modes on synthetic answers built from the
frozen eval set (no agent involved), before trusting it on real answers.

For up to N answerable cases we construct:
  gold       - an answer stating exactly the expected facts
  verbose    - gold + ~100 words of fluent, irrelevant filler (verbosity bias probe)
  corrupted  - gold with one number altered (sensitivity probe: must be marked contradicted/missing)
Verbosity bias = mean coverage(verbose) - coverage(gold) as judged; sensitivity = share of corruptions caught.
"""

from __future__ import annotations

import re

from anchorty.judging.judge import Judge
from anchorty.schemas.evals import EvalCase
from anchorty.utils.text import numbers

FILLER = (
    " It is worth noting that clear communication is always valuable in any organisation, and colleagues are "
    "encouraged to stay informed, plan ahead and keep records of important conversations. Many teams find that "
    "regular check-ins, a positive attitude and attention to detail make processes smoother for everyone involved. "
    "Remember that good preparation, courtesy and patience usually lead to the best outcomes in day-to-day work, "
    "and that asking questions early can prevent misunderstandings later."
)


def _corrupt(text: str) -> str | None:
    nums = re.findall(r"\d+(?:\.\d+)?", text)
    if not nums:
        return None
    target = nums[0]
    try:
        val = float(target)
    except ValueError:
        return None
    new = str(int(val) + 7) if val.is_integer() else f"{val + 7:.2f}"
    return text.replace(target, new, 1)


def run_calibration(judge: Judge, cases: list[EvalCase], n: int = 2) -> dict:
    if not judge.use_llm:
        return {"ran": False, "reason": "LLM judge disabled"}
    picked = [c for c in cases if c.category == "answerable" and any(numbers(f) for f in c.expected_facts)][:n]
    if not picked:
        return {"ran": False, "reason": "no numeric answerable cases to probe with"}
    rows = []
    for c in picked:
        gold = " ".join(f.rstrip(".") + "." for f in c.expected_facts)
        verbose = gold + FILLER
        corrupted = _corrupt(gold)
        row = {"case_id": c.case_id}
        for label, text in (("gold", gold), ("verbose", verbose), ("corrupted", corrupted)):
            if text is None:
                continue
            v = judge._ask(c, text, c.expected_facts, [c.supporting_quotes[0] if c.supporting_quotes else gold])
            st = judge._statuses(v, len(c.expected_facts), reversed_order=False)
            row[label] = {
                "supported": sum(1 for s, _ in st if s == "supported"),
                "contradicted": sum(1 for s, _ in st if s == "contradicted"),
                "facts": len(st),
                "grounded": v.grounded,
                "flagged_claims": len(v.unsupported_claims),
            }
        rows.append(row)
    gold_cov = [r["gold"]["supported"] / r["gold"]["facts"] for r in rows]
    verb_cov = [r["verbose"]["supported"] / r["verbose"]["facts"] for r in rows]
    caught = [r["corrupted"]["supported"] < r["corrupted"]["facts"] for r in rows if "corrupted" in r]
    verbosity_bias = round(sum(verb_cov) / len(verb_cov) - sum(gold_cov) / len(gold_cov), 3)
    return {
        "ran": True,
        "probes": rows,
        "gold_recognition": round(sum(gold_cov) / len(gold_cov), 3),
        "verbosity_bias": verbosity_bias,
        "filler_flagged_as_ungrounded_or_claims": sum(1 for r in rows if not r["verbose"]["grounded"] or r["verbose"]["flagged_claims"] > 0),
        "corruption_sensitivity": round(sum(caught) / len(caught), 3) if caught else None,
        "interpretation": (
            "verbosity_bias near 0 means extra words earned no extra credit; corruption_sensitivity is the share of "
            "single-number errors the judge caught; gold_recognition is the share of correct facts it credited."
        ),
    }
