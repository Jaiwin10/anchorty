"""What people asked a shared agent, boiled down to what its owner can act on.

The owner sees single questions that went unanswered or were marked as unhelpful, grouped by meaning. They do not see
conversations, and nothing here can tell who asked. The public pages say so (`questions_seen_by_owner`).
"""

# No postponed annotations: FastAPI resolves `Mine` and `Readable`, which only exist inside `add_routes`.
from typing import Annotated

import numpy as np
from fastapi import APIRouter, Query
from pydantic import BaseModel, Field, field_validator
from starlette.requests import Request
from starlette.responses import Response

from anchorty.pipeline.factory import load_artifact
from anchorty.retrieval.embedder import get_embedder
from anchorty.server import share
from anchorty.server.errors import ApiError, not_found
from anchorty.server.limits import RateLimit, visitor_address
from anchorty.server.releases import serving
from anchorty.server.service import Service

SAME_MEANING = 0.63  # measured: "vacation days" and "annual leave" 0.66, "annual leave" and "parental leave" 0.60
MAX_QUESTIONS = 1000
MAX_WAITING = 500


class Feedback(BaseModel):
    chat_id: str = Field(..., max_length=80)
    message_id: int
    helpful: bool


class ContactIn(BaseModel):
    contact: str = Field(..., min_length=3, max_length=200, description="How to reach the visitor: an address or a number")
    note: str = Field("", max_length=1000)
    chat_id: str | None = Field(None, max_length=80)

    @field_validator("contact", "note")
    @classmethod
    def _one_line(cls, v: str) -> str:
        return " ".join(v.split())


def group(questions: list[dict], embedder: str) -> list[dict]:
    """Questions that mean the same become one entry, most frequent first. `questions` come newest first."""
    if not questions:
        return []
    vectors = get_embedder(embedder).embed([q["question"] for q in questions])
    groups: list[dict] = []
    centres: list[np.ndarray] = []
    for q, v in zip(questions, vectors, strict=True):
        near = [float(c @ v) for c in centres]
        best = int(np.argmax(near)) if near else -1
        if best >= 0 and near[best] >= SAME_MEANING:
            g = groups[best]
            g["times"] += 1
            g["reasons"] = sorted({*g["reasons"], q["reason"]})
            if q["question"] not in g["also"] and q["question"] != g["question"] and len(g["also"]) < 3:
                g["also"].append(q["question"])
        else:
            centres.append(v)
            groups.append({"question": q["question"], "times": 1, "last_asked_at": q["at"], "reasons": [q["reason"]], "also": []})
    return sorted(groups, key=lambda g: (-g["times"], -g["last_asked_at"]))


def suggestions(service: Service, agent: dict, limit: int = 6) -> list[str]:
    """Questions the current version answers well, for the owner to offer to visitors."""
    ws = serving(service, agent)
    from anchorty.server.views import final_run

    run = final_run(ws) or {"results": []}
    normal = {c["case_id"] for c in (load_artifact(ws, "eval_set.json") or {}).get("cases", []) if c["category"] == "answerable"}
    good = [r["question"] for r in run["results"] if r["passed"] and r["score"] >= 0.95 and r["case_id"] in normal]
    return sorted(good, key=len)[:limit]


def add_routes(api: APIRouter, service: Service, Mine: object, Readable: object) -> None:  # noqa: N803 - these are annotations
    db, cfg = service.db, service.config
    votes, letters = RateLimit(30, 60), RateLimit(5, 3600)

    @api.get("/agents/{agent_id}/insights")
    def insights(agent: Mine, days: Annotated[int, Query(ge=1, le=30)] = 30) -> dict:
        """What visitors and connected programs asked, and what the agent could not help with."""
        asked = db.outside_questions(agent["agent_id"], days, MAX_QUESTIONS)
        missed = [{**a, "reason": "not_helpful" if a["helpful"] == 0 else "declined"} for a in asked if a["declined"] or a["helpful"] == 0]
        per_day: dict[str, int] = {}
        for a in asked:
            per_day[a["day"]] = per_day.get(a["day"], 0) + 1
        return {
            "days": days, "questions": len(asked), "conversations": len({a["chat_id"] for a in asked}), "answered": sum(not a["declined"] for a in asked),
            "helpful": sum(a["helpful"] == 1 for a in asked), "not_helpful": sum(a["helpful"] == 0 for a in asked),
            "per_day": [{"day": d, "questions": n} for d, n in sorted(per_day.items())], "gaps": group(missed, service.settings.embedder)[:50],
            "complete": len(asked) < MAX_QUESTIONS,
        }

    @api.get("/agents/{agent_id}/suggestions")
    def suggest(agent: Readable) -> list[str]:
        return suggestions(service, agent)

    @api.get("/agents/{agent_id}/inbox")
    def inbox(agent: Mine) -> list[dict]:
        """Visitors who asked for a human. The conversation is included: they chose to pass it on."""
        return [{"id": c["id"], "contact": c["contact"], "note": c["note"], "created_at": c["created_at"],
                 "conversation": [{"role": m["role"], "text": m["text"]} for m in db.messages(c["chat_id"])] if c["chat_id"] else []}
                for c in db.contacts(agent["agent_id"])]

    @api.delete("/agents/{agent_id}/inbox/{contact_id}", status_code=204)
    def done_with(agent: Mine, contact_id: int) -> Response:
        if not db.delete_contact(agent["agent_id"], contact_id):
            raise not_found("message")
        return Response(status_code=204)

    @api.post("/public/{slug}/feedback", status_code=204)
    def feedback(slug: str, request: Request, body: Feedback) -> Response:
        votes.use(visitor_address(request, cfg.trusted_proxies))
        _, agent = share.open_share(service, slug)
        if not db.vote(agent["agent_id"], body.chat_id, body.message_id, body.helpful):
            raise not_found("message")
        return Response(status_code=204)

    @api.post("/public/{slug}/contact", status_code=201)
    def contact(slug: str, request: Request, body: ContactIn) -> dict:
        """Ask for a human. With `chat_id` the conversation so far goes along."""
        shared, agent = share.open_share(service, slug)
        if not shared["contact"]:
            raise ApiError(409, "contact_off", "The owner of this agent does not take messages here.")
        letters.use(visitor_address(request, cfg.trusted_proxies))
        if body.chat_id and db.chat(body.chat_id, agent["agent_id"], share.PUBLIC) is None:
            raise not_found("chat")
        if len(db.contacts(agent["agent_id"])) >= MAX_WAITING:
            raise ApiError(429, "inbox_full", "The owner's inbox is full. Try again later.")
        db.add_contact(agent["agent_id"], body.contact, body.note, body.chat_id)
        return {"sent": True}


