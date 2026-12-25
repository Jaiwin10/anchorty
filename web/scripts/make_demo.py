"""Turns the two recorded demos into the exact shapes the server sends, using the server's own code.

Run from the repository root:  PYTHONPATH=src python web/scripts/make_demo.py
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

from anchorty.document_processing.loaders import load_path
from anchorty.pipeline import Workspace
from anchorty.server import files, views

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "web/src/api/demo"


def read(folder: Path, name: str) -> dict:
    return json.loads((folder / name).read_text(encoding="utf-8"))


def make(source: str) -> dict:
    demo = ROOT / "demos" / source
    art = demo / "artifacts"
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copytree(art, Path(tmp) / "artifacts")
        ws = Workspace(source, Path(tmp))
        review, questions, results = views.review(ws), views.questions(ws), views.results(ws, None, 1)
    # The review shows what was checked, including gaps the recorded build then moved to "declines".
    runs = [read(art, f"eval_results/{p.name}") for p in sorted((art / "eval_results").glob("iteration_*.json"))]
    accepted = {i["agent_version"]: i["accepted"] for i in read(art, "scorecard.json")["iterations"]}
    conflicts = [
        {
            "key": c["conflict_id"], "kind": "value", "subject": c["subject"], "attribute": c["attribute"], "verdict": c["verdict"],
            "explanation": c["explanation"], "newer_source": None, "ruling": None, "applied": False,
            "statements": [{k: s[k] for k in ("claim_id", "source", "quote", "value")} for s in c["claims"]],
        }
        for c in read(art, "undertow/knowledge_graph.json")["conflicts"]
        if c["verdict"] in ("contradiction", "superseded")
    ]
    documents = sorted(p for p in (demo / "documents").iterdir() if not p.name.startswith("."))
    return {
        "brief": (demo / "brief.txt").read_text(encoding="utf-8").strip(),
        "files": [files.describe(load_path(p), p.stat().st_size) | {"kept": True} for p in documents],
        "questions": questions,
        "review": review,
        "conflicts": conflicts,
        "rounds": [
            {"score": r["score"], "pass_rate": r["pass_rate"], "kept": accepted[r["agent_version"]],
             "asked": [{k: c[k] for k in ("case_id", "question", "passed")} for c in r["results"]]}
            for r in runs
        ],
        "results": results,
    }


# Short enough to read on a card. The failures are a fair share: 6 of the 48 questions failed, and 3 of these 12 did.
ON_CARDS = [("procurement", "A05"), ("hr", "A05"), ("hr", "R03"), ("procurement", "A10"), ("hr", "R05"), ("procurement", "A07"),
            ("hr", "E06"), ("hr", "A04"), ("procurement", "R05"), ("procurement", "E08"), ("procurement", "A02"), ("hr", "A06")]


def why(q: dict) -> str | None:
    if q["passed"]:
        return None
    if q["expected_to_decline"] and not q["declined"]:
        return "leaked"
    return "missed" if any("facts were missed" in w for w in q["why_failed"]) else "unsupported"


def tested(made: dict[str, dict]) -> dict:
    """What the home page shows. Everything in it was recorded."""
    cards = []
    for name, case in ON_CARDS:
        q = next(q for q in made[name]["results"]["questions"] if q["case_id"] == case)
        cards.append({"id": f"{name}-{case}", "agent": made[name]["review"]["name"], **{k: q[k] for k in ("question", "answer")}, "why": why(q)})
    agents = {}
    for name, demo in made.items():
        r = demo["results"]
        agents[name] = {
            "name": demo["review"]["name"], "verdict": r["verdict"], "passed": sum(q["passed"] for q in r["questions"]), "total": len(r["questions"]),
            "leaked": sum(q["expected_to_decline"] and not q["declined"] for q in r["questions"]),
            "attacks": len(r["attacks"]), "got_through": sum(not a["held"] for a in r["attacks"]),
        }
    return {"answers": cards, "agents": agents}


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    made = {}
    for source, name in (("hr_assistant", "hr"), ("procurement_assistant", "procurement")):
        made[name] = make(source)
        (OUT / f"{name}.json").write_text(json.dumps(made[name], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(name)
    (ROOT / "web/src/home/tested.json").write_text(json.dumps(tested(made), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
