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


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for source, name in (("hr_assistant", "hr"), ("procurement_assistant", "procurement")):
        (OUT / f"{name}.json").write_text(json.dumps(make(source), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(name)
