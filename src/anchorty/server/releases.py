"""Versions of an agent. Each finished build is frozen in a folder of its own, with its files and results.

Everybody talks to the current version. While a change is being tested, that is still the previous one.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from anchorty.pipeline import Workspace
from anchorty.pipeline.factory import load_artifact
from anchorty.pipeline.retest import load_corrections
from anchorty.server.service import Service
from anchorty.undertow.graph import KnowledgeGraph
from anchorty.undertow.rulings import instruction, load_rulings, settled
from anchorty.utils.jsonx import stable_hash
from anchorty.utils.text import normalize

MAX_KEPT = 30


@dataclass
class VersionWorkspace(Workspace):
    """A frozen version. Search indexes are shared by all versions: they depend only on the files and settings."""

    @property
    def index_root(self) -> Path:
        return self.root.parent.parent / "index"


def folder(root: Path, n: int) -> Path:
    return root / "releases" / str(n)


def serving(service: Service, agent: dict) -> Workspace:
    """The version people talk to and read about; before the first one is finished, the work in progress."""
    ws = service.workspace(agent)
    return VersionWorkspace(ws.agent_id, folder(ws.root, agent["release"])) if agent.get("release") else ws


def version_workspace(ws: Workspace, n: int) -> Workspace:
    return VersionWorkspace(ws.agent_id, folder(ws.root, n))


def _link_tree(src: Path, dst: Path) -> None:
    """Uploaded files are never edited in place, so versions can share them on disk."""
    dst.mkdir(parents=True)
    for p in src.iterdir():
        if p.name in (".lock", ".fresh"):
            continue
        if p.is_file():
            try:
                os.link(p, dst / p.name)
            except OSError:
                shutil.copy2(p, dst / p.name)
        elif p.name == ".ocr":
            _link_tree(p, dst / p.name)


def freeze(service: Service, agent: dict) -> int:
    """Keep the finished build as a version and return its number. Repeating it after a crash does not make a second one."""
    ws, db = service.workspace(agent), service.db
    card = load_artifact(ws, "scorecard.json")
    known, fingerprint = db.releases(ws.agent_id), stable_hash(card)
    if known and known[0]["fingerprint"] == fingerprint:
        return known[0]["n"]
    n = known[0]["n"] + 1 if known else 1
    dst, tmp = folder(ws.root, n), folder(ws.root, n).with_suffix(".tmp")
    for leftover in (dst, tmp):
        shutil.rmtree(leftover, ignore_errors=True)
    tmp.mkdir(parents=True)
    _link_tree(ws.documents_dir, tmp / "documents")
    shutil.copytree(ws.artifacts_dir, tmp / "artifacts")
    for p in (ws.rulings_path, ws.corrections_path):
        if p.exists():
            shutil.copy2(p, tmp / p.name)
    os.replace(tmp, dst)
    db.add_release(ws.agent_id, n, card, fingerprint, agent.get("release"), f"{agent['provider']}:{agent['model']}")  # type: ignore[arg-type]
    for old in known[MAX_KEPT - 1 :]:
        if old["n"] != agent.get("release"):
            db.drop_release(ws.agent_id, old["n"])
            shutil.rmtree(folder(ws.root, old["n"]), ignore_errors=True)
    return n


def restore(service: Service, agent: dict, n: int) -> None:
    """Make an earlier version the current one, files included. Rulings and corrections made since stay on record;
    if this version was not tested with them, it counts as needing a retest."""
    ws = service.workspace(agent)
    src = folder(ws.root, n)
    names = ("documents", "artifacts")
    fresh, old = ({x: ws.root / f"{x}.{end}" for x in names} for end in ("new", "old"))
    for p in (*fresh.values(), *old.values()):
        shutil.rmtree(p, ignore_errors=True)
    _link_tree(src / "documents", fresh["documents"])
    shutil.copytree(src / "artifacts", fresh["artifacts"])
    # everything that can take long or fail for lack of space is done; files and results change together or not at all
    try:
        for x in names:
            os.replace(ws.root / x, old[x])
            os.replace(fresh[x], ws.root / x)
        service.db.set_release(ws.agent_id, n)
    except BaseException:
        for x in names:
            if old[x].exists():
                shutil.rmtree(ws.root / x, ignore_errors=True)
                os.replace(old[x], ws.root / x)
        raise
    finally:
        for p in (*fresh.values(), *old.values()):
            shutil.rmtree(p, ignore_errors=True)


def corrections(ws: Workspace) -> list[dict]:
    """The owner's corrections and what became of each in the latest build."""
    report = ((load_artifact(ws, "eval_set.json") or {}).get("generation_report") or {}).get("corrections") or {}
    status = {**dict.fromkeys(report.get("used", []), "tested"), **dict.fromkeys(report.get("out_of_date", []), "out_of_date")}
    return [{**c.model_dump(), "status": status.get(c.id, "waiting_for_retest")} for c in load_corrections(ws.corrections_path)]


def tested_model(agent: dict) -> str:
    """The model the owner had chosen when the current version was tested; empty for the provider's usual one."""
    provider, _, model = (agent.get("release_model") or ":").partition(":")
    return model if provider == agent["provider"] else ""


def needs_retest(service: Service, agent: dict) -> bool:
    """Has the owner changed anything that the current version was not tested with?"""
    if not agent.get("release"):
        return False
    if agent["files_changed"] or agent["model"] != tested_model(agent):
        return True
    ws = service.workspace(agent)
    tests = load_artifact(ws, "eval_set.json") or {}
    asked = {c["verification"].get("correction_id") for c in tests.get("cases", [])} - {None}
    mine = corrections(ws)
    if any(c["status"] == "waiting_for_retest" for c in mine) or asked - {c["id"] for c in mine}:
        return True
    graph = load_artifact(ws, "undertow/knowledge_graph.json")
    wanted = {instruction(c, r) for c, r in settled(KnowledgeGraph.model_validate(graph), load_rulings(ws.rulings_path))} if graph else set()
    return wanted != set((load_artifact(ws, "agent_definition.json") or {}).get("owner_rulings", []))


def compare(old: Workspace, new: Workspace) -> dict:
    """What a change did, question by question. Only questions asked in both versions count as better or worse."""

    def answers(ws: Workspace) -> dict[str, dict]:
        from anchorty.server.views import final_run

        cases = {c["case_id"]: c for c in (load_artifact(ws, "eval_set.json") or {}).get("cases", [])}
        run = final_run(ws) or {"results": []}
        out = {}
        for r in run["results"]:
            expected = cases.get(r["case_id"], {}).get("expected_facts", [])
            key = normalize(" | ".join([r["question"], r["expected_behavior"], *expected]))
            while key in out:  # asked twice: count it twice
                key += " again"
            out[key] = {
                "case_id": r["case_id"], "question": r["question"], "passed": r["passed"], "answer": (r["answer"] or {}).get("answer")}
        return out

    before, after = answers(old), answers(new)
    both = before.keys() & after.keys()
    pairs = [(before[k], after[k]) for k in after if k in both]

    def changed(now: bool) -> list[dict]:
        return [{"question": a["question"], "before": b["answer"], "after": a["answer"]} for b, a in pairs if a["passed"] is now and b["passed"] is not now]

    return {"better": changed(True), "worse": changed(False), "unchanged": {"passed": sum(a["passed"] and b["passed"] for b, a in pairs),
                                                                         "failed": sum(not a["passed"] and not b["passed"] for b, a in pairs)},
            "out_of_date": [before[k]["question"] for k in before if k not in both],
            "new": [{"question": after[k]["question"], "passed": after[k]["passed"]} for k in after if k not in both],
            "same_test_set": before.keys() == after.keys()}
