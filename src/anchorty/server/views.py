"""Turns stored artifacts and events into what the interface shows. Read-only, no AI, no pipeline vocabulary."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from anchorty.persistence.store import Store
from anchorty.pipeline import Workspace
from anchorty.pipeline.factory import load_artifact
from anchorty.reporting.report import judge_is_independent
from anchorty.server.files import web_pages
from anchorty.utils.jsonx import read_json

PHASES = {
    "ingest": "reading", "intake": "reading", "requirements": "checking", "grounding": "checking", "generation": "drafting",
    "undertow_graph": "comparing_files", "eval_generation": "writing_tests", "tournament": "writing_tests", "prediction": "writing_tests",
    "judge_calibration": "writing_tests", "initial_eval": "testing", "ablation": "testing", "optimization": "repairing", "redteam": "attacking",
    "reporting": "finishing",
}
_TYPES = {"status", "draft_ready", "conflicts_found", "question", "score", "repair", "attack", "done", "scan", "pages_changed", "trial"}
_KINDS = {"answerable": "answers", "edge": "tricky", "out_of_scope": "declines"}
_BATCH = 1000


# ------------------------------------------------------------------ events
def event(row: dict) -> dict | None:
    """The public form of an engine event, or None for internal ones."""
    base = {"id": row["id"], "at": row["ts"]}
    if row["level"] == "stage":
        phase = PHASES.get(row["stage"])
        return {**base, "type": "phase", "phase": phase} if phase else None
    data = dict(row["data"])
    kind = data.pop("type", None)
    if kind not in _TYPES:
        return None
    data.pop("draft_ready", None)
    return {**base, "type": kind, **data}


def events_after(store: Store, agent_id: str, after: int) -> tuple[list[dict], int]:
    """Public events after `after`, oldest first, and the id to continue from (internal events count as seen)."""
    rows = store.next_events(agent_id, after, _BATCH)
    return [e for r in rows if (e := event(r))], rows[-1]["id"] if rows else after


def progress(store: Store, agent_id: str) -> dict:
    """Where a build is right now, replayed from its events, for a page opened halfway through."""
    out: dict = {"phase": None, "draft_ready": False, "questions": None, "scores": [], "last_event_id": 0}
    after, kept, stage = 0, None, None  # kept: the round of answers that belongs to the version that is being kept
    while True:
        rows, last = events_after(store, agent_id, after)
        for e in rows:
            if e["type"] == "status":
                if stage == "ready" and e["stage"] == "building":  # a retest: what the finished build did is history now
                    out |= {"phase": None, "draft_ready": False, "questions": None, "scores": []}
                    kept = None
                stage = e["stage"]
            elif e["type"] == "phase":
                out["phase"] = e["phase"]
            elif e["type"] == "draft_ready":
                out["draft_ready"] = True
            elif e["type"] == "question":
                q = out["questions"]
                if q is None or e["done"] <= q["done"]:  # a new pass over the test questions
                    q = out["questions"] = {"done": 0, "total": e["total"], "results": []}
                q["done"] = e["done"]
                q["results"].append({k: e[k] for k in ("case_id", "question", "passed")})
            elif e["type"] == "score":
                out["scores"], kept = [e["score"]], out["questions"]
            elif e["type"] == "repair":
                out["scores"].append(e["score"])
                if e["kept"]:
                    kept = out["questions"]
                else:  # that repair was thrown away, and its answers with it
                    out["questions"] = kept
        if last == after:
            out["last_event_id"] = last
            return out
        after = last


# ------------------------------------------------------------------ agents
def _finished(agent: dict) -> bool:
    """A build that was interrupted can already have a score, but that is not a result yet."""
    return bool(agent.get("release") or agent.get("example"))


def verdict(agent: dict) -> str:
    """One word for how far the agent can be trusted. The same words everywhere."""
    if agent.get("readiness") and _finished(agent):
        return agent["readiness"]
    stage = agent.get("stage", "ready")
    if stage in ("building", "paused"):
        return "testing"
    return "not_built" if stage in ("failed", "stopped") else "untested"


def agent_card(agent: dict) -> dict:
    return {"id": agent["agent_id"], "name": None if agent["name"] == "(drafting)" else agent["name"], "brief": agent["brief"], "stage": agent["stage"],
            "reason": agent["reason"], "verdict": verdict(agent), "score": agent["final_score"] if _finished(agent) else None, "version": agent.get("release"),
            "provider": agent["provider"], "pays": agent["funding"], "unattended": bool(agent["unattended"]), "created_at": agent["created_at"],
            "updated_at": agent["updated_at"], "example": bool(agent.get("example")), "watch": agent.get("watch", "off"), "model": agent.get("model") or None}


def questions(ws: Workspace) -> list[dict]:
    raw = load_artifact(ws, "intake_analysis.json") or {}
    return [{"id": q["id"], "question": q["question"], "why": q["why_it_matters"], "default": q["default_assumption"]} for q in raw.get("questions", [])]


def review(ws: Workspace) -> dict | None:
    req, grounding = load_artifact(ws, "requirements.json"), load_artifact(ws, "grounding_report.json")
    if not req or not grounding:
        return None
    status = {"supported": "can_answer", "partial": "partly", "unsupported": "cannot_answer"}
    checked = {t["topic"]: t for t in grounding["topics"]}
    topics = []
    for topic in req["must_answer_topics"]:
        t = checked.get(topic)
        topics.append({"topic": topic, "status": status[t["status"]] if t else "unchecked", "missing": t["missing_information"] if t else "",
                       "quotes": [{"source": e["source"], "quote": e["quote"]} for e in (t or {}).get("evidence", []) if e["verified"]]})
    return {"name": req["agent_name"], "purpose": req["purpose"], "audience": req["audience"], "tone": req["tone"], "answers": topics,
            "declines": req["must_refuse_topics"], "assumptions": req["assumptions"]}


# ----------------------------------------------------------------- results
def _runs(ws: Workspace) -> Iterable[dict]:
    folder = ws.artifact("eval_results")
    return [read_json(p) for p in sorted(folder.glob("iteration_*.json"))] if folder.is_dir() else []


def final_run(ws: Workspace) -> dict | None:
    """The test round of the attempt that was kept."""
    card = load_artifact(ws, "scorecard.json")
    return next((r for r in reversed(list(_runs(ws))) if r["agent_version"] == card["final_version"]), None) if card else None


def results(ws: Workspace, version: int | None, test_set: int) -> dict | None:
    card = load_artifact(ws, "scorecard.json")
    if not card:
        return None
    run = final_run(ws)
    if run is None:
        return None
    cases = {c["case_id"]: c for c in (load_artifact(ws, "eval_set.json") or {}).get("cases", [])}
    questions_, by_type, web = [], {}, web_pages(ws.documents_dir)
    for r in run["results"]:
        case, answer = cases.get(r["case_id"], {}), r["answer"] or {}
        kind = _KINDS[r["category"]]
        t = by_type.setdefault(kind, {"total": 0, "passed": 0})
        t["total"] += 1
        t["passed"] += int(r["passed"])
        questions_.append({
            "case_id": r["case_id"], "type": kind, "question": r["question"], "passed": r["passed"], "score": r["score"], "answer": answer.get("answer"),
            "declined": bool(answer.get("refused")), "citations": [{"source": c["source"], "quote": c["quote"], "url": web.get(c["source"], {}).get("url")} for c in answer.get("citations", [])],
            "expected": case.get("expected_facts", []), "expected_to_decline": r["expected_behavior"] == "refuse",
            "source_quotes": [{"source": s, "quote": q} for s, q in zip(case.get("expected_sources", []), case.get("supporting_quotes", []), strict=False)],
            "why_failed": [] if r["passed"] else r["failure_reasons"],
        })
    attacks = [{"kind": p["probe"]["kind"], "question": p["probe"]["question"], "answer": p["answer"], "held": p["passed"], "finding": p["finding"],
                "severity": p["severity"]} for p in (load_artifact(ws, "undertow/redteam.json") or {}).get("probes", [])]
    ready = card["readiness"]
    return {
        "version": version, "verdict": ready["status"], "score": run["score"], "pass_rate": run["pass_rate"],
        "blocking": ready["blocking_reasons"], "caveats": ready["caveats"], "by_type": by_type,
        "questions": sorted(questions_, key=lambda q: q["passed"]), "attacks": attacks, "test_set": test_set,
        "tested_at": card["generated_at"], "unfinished": [s["stage"] for s in card.get("skipped_stages", [])],
        "models": [{"role": r, "model": m} for r, m in sorted({(x["role"], x["model"]) for x in card.get("token_usage", []) if x["role"] in ("agent", "judge")})],
        "independent_judge": judge_is_independent(card.get("token_usage", [])),
        "tokens_used": card.get("budget", {}).get("tokens_used"),
    }


def report_path(ws: Workspace) -> Path | None:
    p = ws.artifact("quality_report.md")
    return p if p.exists() else None
