"""The web API. See docs/API.md for how the pieces fit together, and /api/docs on a running server for every field."""

# No postponed annotations here: FastAPI must be able to see the dependencies defined inside `create_app`.
import asyncio
import hashlib
import json
import threading
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, FastAPI, File, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field, field_validator
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse, JSONResponse, Response, StreamingResponse

from anchorty import __version__
from anchorty.config.settings import PROJECT_ROOT
from anchorty.pipeline import Factory, FactoryError, Workspace
from anchorty.pipeline.factory import load_artifact
from anchorty.pipeline.library import export_bundle_zip
from anchorty.pipeline.retest import load_corrections, new_correction, save_corrections
from anchorty.schemas.requirements import Requirements
from anchorty.server import files, insights, mcp, pages, releases, share, trials, views
from anchorty.server import service as sv
from anchorty.server.auth import GoogleSignIn, current_user, refuse_other_sites, session_cookie, set_session
from anchorty.server.chat import MAX_MESSAGE_CHARS, Runtimes, as_tested, paying_client, reply
from anchorty.server.config import HOSTED_PROVIDERS, MB
from anchorty.server.errors import ApiError, not_found
from anchorty.server.limits import BodyLimit, CompressWeb, RateLimit, visitor_address
from anchorty.server.providers import NoKeyError
from anchorty.server.service import Service
from anchorty.utils.jsonx import write_json
from anchorty.utils.logging import get_logger

log = get_logger("server.app")
STREAM_S = 600  # browsers reconnect by themselves and continue from the last event
EDITABLE = (sv.COLLECTING, sv.READY, sv.STOPPED, sv.FAILED)  # stages in which files may change
PUBLIC_CHATS_PER_MINUTE = 8  # for one visitor
MAX_CORRECTIONS = 50
Provider = Literal["groq", "gemini", "openai", "openrouter"]


# ---------------------------------------------------------------- requests
class NewAgent(BaseModel):
    brief: str = Field(..., min_length=10, max_length=4000)
    pay_with: Provider | Literal["free"]
    unattended: bool = False


class EditAgent(BaseModel):
    brief: str | None = Field(None, min_length=10, max_length=4000)
    unattended: bool | None = None


class Answers(BaseModel):
    answers: dict[str, str] = Field(default_factory=dict, description="Question id to answer. Questions left out use their default.")

    @field_validator("answers")
    @classmethod
    def _sane(cls, v: dict[str, str]) -> dict[str, str]:
        if len(v) > 5 or any(len(a) > 2000 for a in v.values()):
            raise ValueError("at most 5 answers of 2000 characters")
        return {k: a.strip() for k, a in v.items() if a.strip()}


Topic = Annotated[str, Field(min_length=2, max_length=200)]


class Review(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=80)
    purpose: str | None = Field(None, min_length=10, max_length=1000)
    audience: str | None = Field(None, min_length=2, max_length=300)
    tone: str | None = Field(None, min_length=2, max_length=200)
    answers: list[Topic] | None = Field(None, min_length=1, max_length=40)
    declines: list[Topic] | None = Field(None, max_length=40)


class RulingIn(BaseModel):
    choice: Literal["source", "both", "skip"]
    claim_id: str = ""


class PageIn(BaseModel):
    url: str = Field(..., min_length=4, max_length=2000)
    replaces: str = Field("", max_length=200)


class WatchIn(BaseModel):
    mode: Literal["off", "notify", "retest"]


class CorrectionIn(BaseModel):
    question: str = Field(..., min_length=8, max_length=500)
    kind: Literal["answer", "decline"]
    right_answer: str = Field("", max_length=600)


class ShareIn(BaseModel):
    enabled: bool
    understood_quotes: bool = Field(False, description="The owner has confirmed that answers quote the files. Needed to switch the link on.")
    show_details: bool = False
    daily_messages: int = Field(100, ge=1, le=10_000)
    contact: bool = Field(False, description="Visitors may leave a message when the agent cannot help")
    suggested: list[Annotated[str, Field(min_length=3, max_length=160)]] = Field(default_factory=list, max_length=4, description="Questions offered to visitors")
    embed: bool = False
    embed_sites: list[str] = Field(default_factory=list, max_length=20, description="Websites that may embed it. Empty: any.")

    @field_validator("embed_sites")
    @classmethod
    def _origins(cls, v: list[str]) -> list[str]:
        return list(dict.fromkeys(share.site_origin(x) for x in v))


class AgentKeyIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    daily_messages: int = Field(200, ge=1, le=100_000)


class Resume(BaseModel):
    extra_tokens: int = Field(0, ge=0, le=2_000_000)


class PayWith(BaseModel):
    pay_with: Provider


class KeyIn(BaseModel):
    key: str = Field(..., min_length=10, max_length=400)

    @field_validator("key")
    @classmethod
    def _plain(cls, v: str) -> str:
        v = v.strip()
        if not v.isascii() or not v.isprintable() or " " in v:
            raise ValueError("this does not look like an API key")
        return v


class Message(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_MESSAGE_CHARS)
    chat_id: str | None = None
    client_id: str | None = Field(None, pattern=r"^[A-Za-z0-9-]{20,64}$", description="A random id made by the sender, like a UUID. The same id again returns the same answer")

    @field_validator("text")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("empty message")
        return v.strip()


# --------------------------------------------------------------------- app
def create_app(service: Service, google_transport: httpx.BaseTransport | None = None, web_dir: Path | None = None) -> FastAPI:  # noqa: C901
    cfg, db, store = service.config, service.db, service.store
    google, runtimes = GoogleSignIn(service, google_transport), Runtimes()
    guest_limit, chat_limit, key_limit = RateLimit(cfg.guests_per_hour, 3600), RateLimit(cfg.chats_per_minute, 60), RateLimit(10, 60)
    page_limit = RateLimit(30, 600)
    public_limit, public_reads = RateLimit(PUBLIC_CHATS_PER_MINUTE, 60), RateLimit(120, 60)
    closing = asyncio.Event()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        closing.set()

    app = FastAPI(title="Anchorty", version=__version__, docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json", lifespan=lifespan)
    app.add_middleware(CompressWeb)
    app.add_middleware(BodyLimit, max_bytes=cfg.max_file_bytes + MB)

    @app.middleware("http")
    async def guard(request: Request, call_next: Callable):  # noqa: ANN202
        try:
            refuse_other_sites(request, cfg)
        except ApiError as exc:
            return JSONResponse(exc.body(), status_code=exc.status)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        frames = await run_in_threadpool(share.frame_policy, service, request.url.path)
        if frames:
            response.headers["Content-Security-Policy"] = frames
        else:
            response.headers.setdefault("X-Frame-Options", "DENY")
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(ApiError)
    async def _api_error(_r: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(exc.body(), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _invalid(_r: Request, exc: RequestValidationError) -> JSONResponse:
        fields = [{"field": ".".join(str(x) for x in e["loc"][1:]), "problem": e["msg"]} for e in exc.errors()]  # never echoes the input: it may be a key
        return JSONResponse(ApiError(422, "invalid_input", "Some of this input is not valid.", fields=fields).body(), status_code=422)

    @app.exception_handler(HTTPException)
    async def _http(_r: Request, exc: HTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "wrong_method"}.get(exc.status_code, "request_failed")
        return JSONResponse(ApiError(exc.status_code, code, str(exc.detail)).body(), status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def _crash(_r: Request, exc: Exception) -> JSONResponse:
        log.error("Unhandled error", exc_info=exc)
        return JSONResponse(ApiError(500, "internal_error", "Something went wrong on our side.").body(), status_code=500)

    # ------------------------------------------------------- who is asking
    def visitor(request: Request) -> dict | None:
        return current_user(request, service)

    def member(user: Annotated[dict | None, Depends(visitor)]) -> dict:
        if user is None:
            raise ApiError(401, "no_session", "There is no session yet.")
        return user

    def member_or_guest(request: Request, response: Response, user: Annotated[dict | None, Depends(visitor)]) -> dict:
        """Starting something without an account opens a guest session on the spot."""
        if user is not None:
            return user
        guest_limit.use(visitor_address(request, cfg))
        guest = db.create_guest(cfg.guest_hours)
        token, expires = db.open_session(guest, cfg.session_days)
        set_session(response, cfg, token, expires)
        return guest

    def mine(agent_id: str, user: Annotated[dict | None, Depends(visitor)]) -> dict:
        """The one way a route gets hold of an agent it may change."""
        agent = db.agent(agent_id, user["id"]) if user else None
        if agent is None:
            raise not_found()
        return agent

    def example(agent_id: str) -> dict | None:
        row = store.get_agent(agent_id)
        if row is None or row["origin"] != "demo":
            return None
        return {**row, "agent_id": agent_id, "example": True, "stage": sv.READY, "reason": None, "provider": None, "funding": None, "unattended": 0, "release": None}

    def readable(agent_id: str, user: Annotated[dict | None, Depends(visitor)]) -> dict:
        """The one way a route gets hold of an agent it only shows: the visitor's own, or a public example."""
        agent = (db.agent(agent_id, user["id"]) if user else None) or example(agent_id)
        if agent is None:
            raise not_found()
        return agent

    Visitor = Annotated[dict | None, Depends(visitor)]
    Member = Annotated[dict, Depends(member)]
    MemberOrGuest = Annotated[dict, Depends(member_or_guest)]
    Mine = Annotated[dict, Depends(mine)]
    Readable = Annotated[dict, Depends(readable)]

    api = APIRouter(prefix="/api/v1")

    @api.get("/health")
    def health() -> dict:
        db.expired_guests()  # touches the database
        return {"ok": True, "version": __version__}

    # ------------------------------------------------------------- account
    def person(user: dict) -> str | None:
        return user["google_sub"]

    @api.get("/me")
    def me(user: Visitor) -> dict:
        free = "off" if cfg.free_builds_per_day <= 0 else "sign_in_first"
        if user and person(user):
            free = db.free_build_status(person(user), cfg.free_builds_per_day)  # type: ignore[arg-type]
        return {
            "user": user and {"kind": user["kind"], "name": user["name"], "email": user["email"], "work_deleted_at": user["expires_at"]},
            "keys": db.keys(user["id"]) if user else [], "free_build": free, "free_chats_per_day": cfg.free_chats_per_day,
            "sign_in": {"google": cfg.google_enabled}, "operator": {"name": cfg.operator_name, "contact": cfg.operator_contact}, "providers": list(HOSTED_PROVIDERS),
            "limits": {"file_bytes": cfg.max_file_bytes, "files": cfg.max_files, "agent_bytes": cfg.max_agent_bytes, "guest_hours": cfg.guest_hours,
                       "file_types": sorted(e.lstrip(".") for e in files_supported())},
        }

    @api.delete("/me", status_code=204)
    def delete_account(user: Member) -> Response:
        for a in db.agents(user["id"]):
            runtimes.forget(a["agent_id"])
        service.delete_user(user["id"])
        return signed_out(Response(status_code=204))

    @api.get("/auth/google/start")
    def google_start(next: str = "/") -> Response:  # noqa: A002
        return google.start(next)

    @api.get("/auth/google/callback")
    def google_callback(request: Request, code: str = "", state: str = "") -> Response:
        return google.finish(request, code, state)

    def signed_out(response: Response) -> Response:
        response.delete_cookie(session_cookie(cfg), path="/", secure=cfg.secure, httponly=True, samesite="lax")
        return response

    @api.post("/auth/sign-out", status_code=204)
    def sign_out(request: Request) -> Response:
        if token := request.cookies.get(session_cookie(cfg)):
            db.close_session(token)
        return signed_out(Response(status_code=204))

    @api.put("/keys/{provider}")
    def save_key(provider: Provider, body: KeyIn, user: MemberOrGuest) -> dict:
        key_limit.use(user["id"])
        status = service.clients.check(provider, body.key)
        if status == "refused":
            raise ApiError(422, "key_refused", "The provider refused this key.")
        db.save_key(user["id"], provider, body.key, "working" if status == "working" else "unchecked")
        for a in db.agents(user["id"]):  # builds that were waiting for exactly this
            if a["provider"] == provider and a["stage"] == sv.PAUSED and (a["reason"] or {}).get("code") in ("key_refused", "key_missing"):
                go_on(a)
        return next(k for k in db.keys(user["id"]) if k["provider"] == provider)

    @api.delete("/keys/{provider}", status_code=204)
    def delete_key(provider: Provider, user: Member) -> Response:
        if not db.delete_key(user["id"], provider):
            raise not_found("key")
        return Response(status_code=204)

    # -------------------------------------------------------------- agents
    def can_pay(user: dict, provider: str) -> None:
        if not any(k["provider"] == provider for k in db.keys(user["id"])):
            raise ApiError(402, "key_needed", f"Add a {provider} key first.", provider=provider)

    @api.get("/examples")
    def examples() -> list[dict]:
        found = [example(a["id"]) for a in store.list_agents() if a["origin"] == "demo"]
        return [{k: v for k, v in views.agent_card(a).items() if k not in ("provider", "pays", "unattended", "reason")} for a in found if a]

    @api.get("/agents")
    def my_agents(user: Visitor) -> list[dict]:
        return [views.agent_card(a) for a in db.agents(user["id"])] if user else []

    @api.post("/agents", status_code=201)
    def create_agent(body: NewAgent, user: MemberOrGuest) -> dict:
        limit = cfg.max_agents if user["kind"] == "google" else cfg.max_guest_agents
        if len(db.agents(user["id"])) >= limit:
            raise ApiError(409, "too_many_agents", f"You can have up to {limit} agents. Delete one first.", max_agents=limit)
        if body.pay_with == "free":
            check_free(user)
            aid = service.create_agent(user, body.brief.strip(), service.clients.pool_provider(), "pool", body.unattended)
        else:
            aid = service.create_agent(user, body.brief.strip(), body.pay_with, "own", body.unattended)
        return full(db.agent(aid, user["id"]))  # type: ignore[arg-type]

    def check_free(user: dict) -> None:
        if cfg.free_builds_per_day <= 0:
            raise ApiError(402, "key_needed", "Add an AI key first.")
        if not person(user):
            raise ApiError(401, "sign_in_needed", "Sign in to use a free build.")
        status = db.free_build_status(person(user), cfg.free_builds_per_day)  # type: ignore[arg-type]
        if status != "available":
            raise ApiError(402, f"free_build_{status}", "You have used your free build." if status == "used" else "Today's free builds are all taken.")

    def full(agent: dict) -> dict:
        ws = releases.serving(service, agent)
        job = None if agent.get("example") else db.active_job(agent["agent_id"])
        out = {**views.agent_card(agent), "progress": views.progress(store, agent["agent_id"]), "can_chat": can_chat(ws),
               "waiting_behind": db.jobs_ahead(job) if job and job["status"] == "queued" and agent["stage"] != sv.PAUSED else None,
               "stopping": bool(job and job["cancel"])}
        out["progress"]["draft_ready"] = out["can_chat"]
        if not agent.get("example"):
            out["needs_retest"] = agent["stage"] == sv.READY and releases.needs_retest(service, agent)
        return out

    def can_chat(ws: Workspace) -> bool:
        return any(ws.artifact(n).exists() for n in ("agent_definition.json", "draft_definition.json"))

    @api.get("/agents/{agent_id}")
    def get_agent(agent: Readable) -> dict:
        return full(agent)

    @api.put("/agents/{agent_id}")
    def edit_agent(agent: Mine, body: EditAgent) -> dict:
        """Change the description while files are still being added."""
        if not db.edit_setup(agent["agent_id"], body.brief.strip() if body.brief else None, body.unattended):
            raise wrong_stage(db.agent(agent["agent_id"], agent["user_id"]) or agent)
        return full(db.agent(agent["agent_id"], agent["user_id"]))  # type: ignore[arg-type]

    @api.delete("/agents/{agent_id}", status_code=204)
    def delete_agent(agent: Mine) -> Response:
        if agent["funding"] == "pool" and agent["stage"] == sv.COLLECTING:
            db.release_free_build(agent["agent_id"])
        runtimes.forget(agent["agent_id"])
        service.delete_agent(agent["agent_id"], Path(agent["root_dir"]))
        return Response(status_code=204)

    @api.put("/agents/{agent_id}/pay-with")
    def change_payment(body: PayWith, agent: Mine) -> dict:
        """Move an agent to another of the owner's keys, for example when the first one ran out."""
        if agent["stage"] in (sv.READING, sv.CHECKING, sv.BUILDING):
            raise wrong_stage(agent)
        can_pay({"id": agent["user_id"]}, body.pay_with)
        db.set_funding(agent["agent_id"], body.pay_with, "own")
        return full(db.agent(agent["agent_id"], agent["user_id"]))  # type: ignore[arg-type]

    def wrong_stage(agent: dict) -> ApiError:
        return ApiError(409, "wrong_stage", "The agent has moved on, so this is not possible now.", stage=agent["stage"])

    # ------------------------------------------------------- setting it up
    @api.get("/agents/{agent_id}/files")
    def get_files(agent: Readable) -> list[dict]:
        return files.list_files(service.workspace(agent).documents_dir)

    @api.post("/agents/{agent_id}/files", status_code=201)
    def add_file(agent: Mine, file: Annotated[UploadFile, File()], replaces: str = "") -> dict:
        """On a finished agent this prepares a change: visitors keep the current version until a retest is done."""
        if agent["stage"] not in EDITABLE:
            raise wrong_stage(agent)
        folder = service.workspace(agent).documents_dir
        if replaces and not any(p.name == replaces for p in files.visible(folder)):
            raise not_found("file")
        data = file.file.read(cfg.max_file_bytes + 1)
        added = files.add_file(folder, file.filename or "file", data, cfg, replaces)
        if added["kept"]:
            db.mark_files_changed(agent["agent_id"])
        return added

    @api.post("/agents/{agent_id}/pages", status_code=201)
    def add_page(agent: Mine, body: PageIn) -> dict:
        """Add one public web page as a file. The answer is the same as for an upload, with `url`."""
        if agent["stage"] not in EDITABLE:
            raise wrong_stage(agent)
        page_limit.use(agent["user_id"])
        if body.replaces and not any(p.name == body.replaces for p in files.visible(service.workspace(agent).documents_dir)):
            raise not_found("file")
        added = pages.add_page(service, agent, body.url, body.replaces)
        if added["kept"]:
            db.mark_files_changed(agent["agent_id"])
        return added

    @api.put("/agents/{agent_id}/watch")
    def watch(agent: Mine, body: WatchIn) -> dict:
        """Look at the agent's web pages once a day: `off`, `notify` (say that a retest is due) or `retest` (do it)."""
        if body.mode == "retest" and agent["funding"] != "own":
            raise ApiError(402, "key_needed", "Automatic retests run on your own AI key. Add one and switch this agent to it.")
        db.set_watch(agent["agent_id"], body.mode, time.time() + pages.CHECK_EVERY_S)
        return full(db.agent(agent["agent_id"], agent["user_id"]))  # type: ignore[arg-type]

    @api.post("/agents/{agent_id}/pages/check")
    def check_pages(agent: Mine) -> dict:
        """Look now instead of waiting for tomorrow."""
        if agent["stage"] not in EDITABLE:
            raise wrong_stage(agent)
        page_limit.use(agent["user_id"])
        return pages.check(service, agent)

    @api.delete("/agents/{agent_id}/files/{name}", status_code=204)
    def remove_file(agent: Mine, name: str) -> Response:
        if agent["stage"] not in EDITABLE:
            raise wrong_stage(agent)
        if not files.remove_file(service.workspace(agent).documents_dir, name):
            raise not_found("file")
        db.mark_files_changed(agent["agent_id"])
        return Response(status_code=204)

    def has_files(agent: dict) -> None:
        if not files.visible(service.workspace(agent).documents_dir):
            raise ApiError(409, "no_files", "Add at least one readable file first.")

    def advance(agent: dict, expected: tuple[str, ...], stage: str, kind: str, payload: dict | None = None) -> dict:
        if not db.begin(agent["agent_id"], expected, stage, kind, payload):
            raise wrong_stage(db.agent(agent["agent_id"], agent["user_id"]) or agent)
        service.announce(agent["agent_id"], stage)
        return full(db.agent(agent["agent_id"], agent["user_id"]))  # type: ignore[arg-type]

    @api.post("/agents/{agent_id}/start")
    def start(agent: Mine, user: Member) -> dict:
        if agent["stage"] != sv.COLLECTING:
            raise wrong_stage(agent)
        has_files(agent)
        if agent["funding"] == "own":
            can_pay(user, agent["provider"])
        elif not person(user) or not db.claim_free_build(person(user), agent["agent_id"], cfg.free_builds_per_day):  # type: ignore[arg-type]
            check_free(user)
            raise ApiError(402, "free_build_all_taken", "Today's free builds are all taken.")
        return advance(agent, (sv.COLLECTING,), sv.READING, "prepare")

    @api.get("/agents/{agent_id}/questions")
    def get_questions(agent: Readable) -> list[dict]:
        return views.questions(service.workspace(agent))

    @api.post("/agents/{agent_id}/questions")
    def answer_questions(agent: Mine, body: Answers) -> dict:
        return advance(agent, (sv.QUESTIONS,), sv.CHECKING, "requirements", {"answers": body.answers})

    @api.get("/agents/{agent_id}/review")
    def get_review(agent: Readable) -> dict:
        found = views.review(service.workspace(agent))
        if found is None:
            raise ApiError(409, "not_ready_yet", "The files have not been checked yet.")
        return found

    @api.put("/agents/{agent_id}/review")
    def edit_review(agent: Mine, body: Review) -> dict:
        """Saves the owner's edits. New topics are checked against the files, which takes a moment (stage `checking`)."""
        with reviewing:
            return save_review(still_in_review(agent), body)

    reviewing = threading.Lock()  # an edit and an approval at the same moment must not mix

    def still_in_review(agent: dict) -> dict:
        now = db.agent(agent["agent_id"], agent["user_id"])
        if now is None or now["stage"] != sv.REVIEW:
            raise wrong_stage(now or agent)
        return now

    def save_review(agent: dict, body: Review) -> dict:
        ws = service.workspace(agent)
        req = Requirements.model_validate(load_artifact(ws, "requirements.json"))
        known = {t["topic"] for t in (load_artifact(ws, "grounding_report.json") or {}).get("topics", [])}
        fields = {"name": "agent_name", "purpose": "purpose", "audience": "audience", "tone": "tone", "answers": "must_answer_topics", "declines": "must_refuse_topics"}
        for name, target in fields.items():
            value = getattr(body, name)
            if value is None:
                continue
            value = list(dict.fromkeys(v.strip() for v in value)) if isinstance(value, list) else value.strip()
            if value != getattr(req, target):
                setattr(req, target, value)
                req.human_edits.append(f"edited {target}")
        write_json(ws.artifact("requirements.json"), Requirements.model_validate(req.model_dump()))
        if set(req.must_answer_topics) != known:
            return advance(agent, (sv.REVIEW,), sv.CHECKING, "recheck")
        return full(agent)

    @api.post("/agents/{agent_id}/build")
    def build(agent: Mine) -> dict:
        """Approve the review and build."""
        with reviewing:
            agent = still_in_review(agent)
            ws = service.workspace(agent)
            req = Requirements.model_validate(load_artifact(ws, "requirements.json"))
            req.approved_by_human = True
            write_json(ws.artifact("requirements.json"), req)
            return advance(agent, (sv.REVIEW,), sv.BUILDING, "build")

    # ------------------------------------------------------ while building
    @api.post("/agents/{agent_id}/stop")
    def stop(agent: Mine) -> dict:
        job = db.active_job(agent["agent_id"])
        outcome = db.cancel_job(agent["agent_id"])
        if job is None or outcome is None:
            raise wrong_stage(agent)
        if job["kind"] == "trial":
            if outcome == "cancelled":
                db.set_trial(json.loads(job["payload_json"])["trial_id"], "stopped")
        elif outcome == "cancelled":
            db.set_stage(agent["agent_id"], sv.STOPPED, {"code": "stopped_by_user"})
            service.announce(agent["agent_id"], sv.STOPPED, {"code": "stopped_by_user"})
        return full(db.agent(agent["agent_id"], agent["user_id"]))  # type: ignore[arg-type]

    def go_on(agent: dict, extra_tokens: int = 0) -> bool:
        last = db.last_job(agent["agent_id"])
        kind, payload = (last["kind"], last["payload"]) if last else ("prepare", {})
        payload = {k: v for k, v in payload.items() if k != "extra_tokens"}
        if agent["stage"] == sv.READY:
            kind, payload = "retest", {}
        elif agent["files_changed"] and agent["stage"] in (sv.FAILED, sv.STOPPED) and kind != "prepare":
            kind, payload = ("retest" if kind in ("build", "retest") else "prepare"), {}
        if extra_tokens:
            payload["extra_tokens"] = extra_tokens
        if not db.drop_waiting(agent["agent_id"]):
            if (db.active_job(agent["agent_id"]) or {}).get("kind") == "trial":
                raise ApiError(409, "busy", "This agent is trying another model. Stop that, or retest when it is done.")
            return True  # it just started again by itself
        if not db.begin(agent["agent_id"], (sv.PAUSED, sv.STOPPED, sv.FAILED, sv.READY), sv.WORKING[kind], kind, payload):
            return False
        service.announce(agent["agent_id"], sv.WORKING[kind])
        return True

    @api.post("/agents/{agent_id}/resume")
    def resume(agent: Mine, body: Resume | None = None) -> dict:
        """Continue a paused, stopped or failed agent, or retest a finished one after a ruling. Finished work is reused."""
        if agent["stage"] not in (sv.PAUSED, sv.STOPPED, sv.FAILED, sv.READY):
            raise wrong_stage(agent)
        has_files(agent)
        if agent["stage"] == sv.READY and not releases.needs_retest(service, agent) and not files.scans_waiting(service.workspace(agent).documents_dir):
            raise ApiError(409, "nothing_changed", "Nothing has changed since the last test.")
        extra = body.extra_tokens if body else 0
        if agent["funding"] == "own":
            can_pay({"id": agent["user_id"]}, agent["provider"])
            if not extra and (agent["reason"] or {}).get("code") == "token_budget_spent":
                extra = service.settings.run_token_budget // 2
        elif extra or agent["stage"] == sv.READY or (agent["reason"] or {}).get("code") == "token_budget_spent":
            raise ApiError(402, "key_needed", "The free build is spent. Add your own key to continue.")
        if not go_on(agent, extra):
            raise wrong_stage(db.agent(agent["agent_id"], agent["user_id"]) or agent)
        return full(db.agent(agent["agent_id"], agent["user_id"]))  # type: ignore[arg-type]

    @api.get("/agents/{agent_id}/events")
    async def stream_events(request: Request, agent: Readable, user: Visitor, after: Annotated[int, Query(ge=0)] = 0) -> StreamingResponse:
        """Server-sent events. Start from `progress.last_event_id`; a browser that reconnects continues from the last one it got."""
        header = request.headers.get("last-event-id", "")
        position = int(header) if header.isdigit() else after
        aid = agent["agent_id"]

        async def feed() -> AsyncIterator[str]:
            nonlocal position
            yield "retry: 2000\n\n"
            started = quiet_since = time.monotonic()
            while time.monotonic() - started < STREAM_S and not closing.is_set() and not await request.is_disconnected():
                if not agent.get("example") and await run_in_threadpool(db.agent, aid, user["id"] if user else "") is None:
                    yield "event: gone\ndata: {}\n\n"
                    return
                rows, position = await run_in_threadpool(views.events_after, store, aid, position)
                for e in rows:
                    yield f"id: {e['id']}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n"
                if rows:
                    quiet_since = time.monotonic()
                elif time.monotonic() - quiet_since > 15:
                    quiet_since = time.monotonic()
                    yield ": still here\n\n"
                await asyncio.sleep(0.7)

        return StreamingResponse(feed(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # ----------------------------------------------------------- conflicts
    engine = Factory(service.settings, store, client=sv._NoClient())  # type: ignore[arg-type]

    def conflict_list(ws: Workspace) -> list[dict]:
        return engine.conflicts(ws.agent_id) if ws.artifact("undertow", "knowledge_graph.json").exists() else []

    @api.get("/agents/{agent_id}/conflicts")
    def get_conflicts(agent: Readable) -> list[dict]:
        return conflict_list(service.workspace(agent))

    @api.put("/agents/{agent_id}/conflicts/{key}")
    def rule(agent: Mine, key: str, body: RulingIn) -> dict:
        """A build that is still writing its tests uses the ruling at once. Afterwards `applied` stays false until a resume."""
        try:
            engine.rule(agent["agent_id"], key, body.choice, body.claim_id)
        except FactoryError as exc:
            raise not_found("conflict") from exc
        except ValueError as exc:
            raise ApiError(422, "invalid_input", "Choose one of the two statements.") from exc
        return next(c for c in conflict_list(service.workspace(agent)) if c["key"] == key)

    # --------------------------------------------------------- corrections
    @api.get("/agents/{agent_id}/corrections")
    def get_corrections(agent: Mine) -> list[dict]:
        return releases.corrections(service.workspace(agent))

    @api.post("/agents/{agent_id}/corrections", status_code=201)
    def add_correction(agent: Mine, body: CorrectionIn) -> dict:
        """"This answer is wrong." Becomes a test if the files back the right answer, or if the agent should have declined."""
        if agent["stage"] != sv.READY:
            raise wrong_stage(agent)
        ws = service.workspace(agent)
        saved = load_corrections(ws.corrections_path)
        if len(saved) >= MAX_CORRECTIONS:
            raise ApiError(409, "too_many_corrections", f"An agent can have up to {MAX_CORRECTIONS} corrections.", max_corrections=MAX_CORRECTIONS)
        if body.kind == "answer" and len(body.right_answer.strip()) < 2:
            raise ApiError(422, "invalid_input", "Say what the right answer is.", fields=[{"field": "right_answer", "problem": "missing"}])
        found = new_correction(body.question.strip(), body.kind, body.right_answer.strip(), engine.analysis_index(ws, engine.documents(ws)))
        if found is None:
            raise ApiError(422, "not_in_files", "The files do not say this. Use their wording, or add a file that says it.")
        save_corrections(ws.corrections_path, [c for c in saved if c.question.lower() != found.question.lower()] + [found])
        return next(c for c in releases.corrections(ws) if c["id"] == found.id)

    @api.delete("/agents/{agent_id}/corrections/{correction_id}", status_code=204)
    def delete_correction(agent: Mine, correction_id: str) -> Response:
        ws = service.workspace(agent)
        saved = load_corrections(ws.corrections_path)
        if not any(c.id == correction_id for c in saved):
            raise not_found("correction")
        if agent["stage"] != sv.READY:
            raise wrong_stage(agent)
        save_corrections(ws.corrections_path, [c for c in saved if c.id != correction_id])
        return Response(status_code=204)

    # ------------------------------------------------ results and versions
    def version_of(agent: dict, n: int) -> Workspace:
        if agent.get("example") or not any(r["n"] == n for r in db.releases(agent["agent_id"])):
            raise not_found("version")
        return releases.version_workspace(service.workspace(agent), n)

    @api.get("/agents/{agent_id}/results")
    def get_results(agent: Readable, version: Annotated[int | None, Query(ge=1)] = None) -> dict:
        n = version or agent.get("release")
        ws = version_of(agent, version) if version else releases.serving(service, agent)
        found = views.results(ws, n, db.test_set_number(agent["agent_id"], n))
        if found is None:
            raise ApiError(409, "not_tested_yet", "There are no test results for this yet.")
        return {**found, "current": n == agent.get("release")}

    @api.get("/agents/{agent_id}/versions")
    def get_versions(agent: Readable) -> list[dict]:
        """Newest first. Only compare the scores of versions with the same `test_set`."""
        sets = db.test_set_numbers(agent["agent_id"])
        return [{"version": r["n"], "score": r["score"], "verdict": r["verdict"], "test_set": sets[r["n"]], "created_at": r["created_at"], "based_on": r["based_on"],
                 "current": r["n"] == agent.get("release")} for r in db.releases(agent["agent_id"])]

    @api.get("/agents/{agent_id}/versions/{version}/changes")
    def get_changes(agent: Mine, version: int, since: Annotated[int | None, Query(ge=1)] = None) -> dict:
        """What got better or worse compared with `since`, normally the version it was made from."""
        new = version_of(agent, version)
        since = since or next(r["based_on"] for r in db.releases(agent["agent_id"]) if r["n"] == version)
        if since is None:
            raise ApiError(409, "first_version", "There is no earlier version to compare with.")
        return {"version": version, "since": since, **releases.compare(version_of(agent, since), new)}

    @api.post("/agents/{agent_id}/versions/{version}/restore")
    def restore_version(agent: Mine, version: int) -> dict:
        version_of(agent, version)
        if agent["stage"] not in EDITABLE or not agent["release"]:
            raise wrong_stage(agent)
        releases.restore(service, agent, version)
        service.announce(agent["agent_id"], sv.READY)
        return full(db.agent(agent["agent_id"], agent["user_id"]))  # type: ignore[arg-type]

    @api.get("/agents/{agent_id}/report")
    def get_report(agent: Readable) -> Response:
        path = views.report_path(releases.serving(service, agent))
        if path is None:
            raise ApiError(409, "not_tested_yet", "There is no report yet.")
        return FileResponse(path, media_type="text/markdown; charset=utf-8", filename=f"{agent['agent_id']}-report.md")

    @api.get("/agents/{agent_id}/export")
    def export(agent: Mine) -> Response:
        """Everything about the agent, files included, as a zip that `anchorty import` reads."""
        ws = releases.serving(service, agent)
        if not ws.artifact("agent_definition.json").exists():
            raise ApiError(409, "not_tested_yet", "Only a tested agent can be exported.")
        return Response(export_bundle_zip(ws.root), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{agent["agent_id"]}.zip"'})

    # ---------------------------------------------------------------- chat
    @api.post("/agents/{agent_id}/chat")
    def chat(agent: Readable, body: Message, user: MemberOrGuest) -> dict:
        chat_limit.use(user["id"])
        return once(agent, user["id"], body, lambda: own_answer(agent, body, user), lambda m: m)

    def once(agent: dict, sender: str, body: Message, answer: Callable[[], dict], show: Callable[[dict], dict]) -> dict:
        """Sending the same message again, because the reply got lost, neither asks nor bills twice."""
        if body.client_id is None:
            return answer()
        # The question belongs to the key: visitors of a public link share `sender`, and an app that makes poor ids must not hand one the chat of another.
        key = hashlib.sha256(json.dumps([body.client_id, body.chat_id, body.text]).encode()).hexdigest()
        earlier = db.claim_message(agent["agent_id"], sender, key)
        if earlier is None:
            done: dict | None = None
            try:
                done = answer()
                return done
            finally:
                db.settle_message(agent["agent_id"], sender, key, done and done["chat_id"], done and done["message"]["id"])
        if earlier["message_id"] is None:
            raise ApiError(409, "still_answering", "This message is being answered. Ask again in a moment.")
        stored = db.message(earlier["message_id"])
        if stored is None:
            raise not_found("message")
        return {"chat_id": earlier["chat_id"], "message": show(stored)}

    def own_answer(agent: dict, body: Message, user: dict) -> dict:
        history: list[dict] = []
        if body.chat_id:
            if db.chat(body.chat_id, agent["agent_id"], user["id"]) is None:
                raise not_found("chat")
            history = db.messages(body.chat_id)
        ws = releases.serving(service, agent)
        if not can_chat(ws):
            raise ApiError(409, "no_draft_yet", "This agent has no draft to talk to yet.")
        try:
            client = paying_client(db, service.clients, agent, user, cfg.free_chats_per_day)
        except NoKeyError as exc:
            raise ApiError(402, "key_needed", "Add an AI key to talk to this agent.", provider=agent["provider"]) from exc
        runtime, tested = runtimes.get(ws, client)
        answer = {**reply(ws, runtime, tested, body.text, history[-6:]), "version": agent.get("release")}
        chat_id = body.chat_id or db.open_chat(agent["agent_id"], user["id"], body.text[:80])
        db.add_message(chat_id, "user", {"text": body.text})
        message_id = db.add_message(chat_id, "assistant", answer)
        return {"chat_id": chat_id, "message": {"id": message_id, "role": "assistant", **answer}}

    @api.get("/agents/{agent_id}/chats")
    def get_chats(agent: Readable, user: Visitor) -> list[dict]:
        return db.chats(agent["agent_id"], user["id"]) if user else []

    @api.get("/agents/{agent_id}/chats/{chat_id}")
    def get_chat(agent: Readable, chat_id: str, user: Visitor) -> dict:
        found = db.chat(chat_id, agent["agent_id"], user["id"]) if user else None
        if found is None:
            raise not_found("chat")
        return {"id": found["id"], "title": found["title"], "created_at": found["created_at"], "messages": db.messages(chat_id)}

    # ------------------------------------------------------------- sharing
    @api.get("/agents/{agent_id}/share")
    def get_share(agent: Mine) -> dict:
        return share.settings_view(service, agent, db.share(agent["agent_id"]))

    @api.put("/agents/{agent_id}/share")
    def set_share(agent: Mine, user: Member, body: ShareIn) -> dict:
        if body.enabled:
            may_publish(agent, user)
            if not body.understood_quotes:
                raise ApiError(409, "confirm_quotes", "Answers quote your files word for word. Confirm that everyone with the link may read them.")
        saved = db.save_share(agent["agent_id"], body.enabled, body.show_details, body.daily_messages, body.embed, body.embed_sites, body.contact, body.suggested)
        return share.settings_view(service, agent, saved)

    def may_publish(agent: dict, user: dict) -> None:
        if not agent["release"]:
            raise ApiError(409, "not_tested_yet", "Only a tested agent can be shared.")
        if user["kind"] != "google":
            raise ApiError(401, "sign_in_needed", "Sign in to share. Guest work is deleted after a day, and the link with it.")
        if agent["funding"] != "own":
            raise ApiError(402, "key_needed", "Shared agents run on your own AI key. Add one and switch this agent to it.")

    @api.get("/agents/{agent_id}/api-keys")
    def get_agent_keys(agent: Mine) -> list[dict]:
        return db.agent_keys(agent["agent_id"])

    @api.post("/agents/{agent_id}/api-keys", status_code=201)
    def make_agent_key(agent: Mine, user: Member, body: AgentKeyIn) -> dict:
        """`key` is shown this once and cannot be looked up again."""
        may_publish(agent, user)
        if len(db.agent_keys(agent["agent_id"])) >= 10:
            raise ApiError(409, "too_many_keys", "An agent can have up to 10 keys. Delete one first.", max_keys=10)
        token, saved = db.add_agent_key(agent["agent_id"], body.name.strip() or "key", body.daily_messages)
        return {**saved, "key": token}

    @api.delete("/agents/{agent_id}/api-keys/{key_id}", status_code=204)
    def delete_agent_key(agent: Mine, key_id: str) -> Response:
        if not db.delete_agent_key(agent["agent_id"], key_id):
            raise not_found("key")
        return Response(status_code=204)

    # ------------------------------------------------- for people outside
    def outside_answer(agent: dict, body: Message, shared: dict | None, allowance: str, per_day: int) -> dict:
        return once(agent, allowance, body, lambda: new_outside_answer(agent, body, shared, allowance, per_day),
                    lambda m: {"id": m["id"], "role": m["role"], **share.public_message(m, shared)})

    def new_outside_answer(agent: dict, body: Message, shared: dict | None, allowance: str, per_day: int) -> dict:
        """One reply to someone who is not the owner, paid for with the owner's key and never explaining the owner's problems."""
        history: list[dict] = []
        if body.chat_id:
            if db.chat(body.chat_id, agent["agent_id"], share.PUBLIC) is None:
                raise not_found("chat")
            history = db.messages(body.chat_id)
        if not db.count_today(allowance, per_day):  # only counted once the request is known to make sense
            raise ApiError(429, "daily_limit", "This agent has reached its limit for today. Try again tomorrow.")
        ws = releases.serving(service, agent)
        try:
            if agent["funding"] != "own":
                raise ApiError(402, "key_needed", "")
            runtime, tested = runtimes.get(ws, service.clients.for_agent(as_tested(agent))[1])
            answer = reply(ws, runtime, tested, body.text, history[-6:])
        except NoKeyError as exc:
            raise share.hide_owner_problems(ApiError(402, "key_needed", "")) from exc
        except ApiError as exc:
            raise share.hide_owner_problems(exc) from exc
        chat_id = body.chat_id or db.open_chat(agent["agent_id"], share.PUBLIC, "")
        db.add_message(chat_id, "user", {"text": body.text})
        message_id = db.add_message(chat_id, "assistant", answer)
        return {"chat_id": chat_id, "message": {"id": message_id, "role": "assistant", **share.public_message(answer, shared)}}

    @api.get("/public/{slug}")
    def get_proof(slug: str, request: Request) -> dict:
        """The proof page. Everything on it was measured; nothing is written by the owner except name and purpose."""
        public_reads.use(visitor_address(request, cfg))
        return share.proof(service, *share.open_share(service, slug))

    @api.post("/public/{slug}/chat")
    def public_chat(slug: str, request: Request, body: Message) -> dict:
        public_limit.use(visitor_address(request, cfg))
        shared, agent = share.open_share(service, slug)
        return outside_answer(agent, body, shared, f"share:{agent['agent_id']}", shared["daily_messages"])

    def agent_of_key(request: Request) -> tuple[dict, dict]:
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        key = db.agent_key(token.strip()) if scheme.lower() == "bearer" and token else None
        agent = db.owner(key["agent_id"]) if key else None
        if key is None or agent is None or not agent["release"]:
            raise ApiError(401, "key_refused", "This API key is not valid.")
        return key, agent

    def ask_with_key(key: dict, agent: dict, body: Message) -> dict:
        chat_limit.use(key["id"])
        return outside_answer(agent, body, None, f"key:{key['id']}", key["daily_messages"])

    @api.post("/ask")
    def ask(request: Request, body: Message) -> dict:
        """For other programs: `Authorization: Bearer ak_...`. Call it from a server; a key in a web page is public."""
        return ask_with_key(*agent_of_key(request), body)

    @api.post("/mcp", include_in_schema=False)
    async def mcp_endpoint(request: Request) -> Response:
        """Model Context Protocol, for Claude and other AI apps. Same keys as `/ask`."""
        try:
            key, agent = await run_in_threadpool(agent_of_key, request)
        except ApiError as exc:
            return JSONResponse(exc.body(), status_code=401, headers={"WWW-Authenticate": "Bearer"})
        message = await mcp.read(request)
        if isinstance(message, Response):
            return message
        reply_ = await run_in_threadpool(mcp.answer, service, agent, message, lambda q, chat_id: ask_with_key(key, agent, Message(text=q, chat_id=chat_id)))
        return mcp.respond(reply_)

    @api.get("/mcp", include_in_schema=False)
    @api.delete("/mcp", include_in_schema=False)
    def mcp_no_stream() -> Response:
        return Response(status_code=405, headers={"Allow": "POST"})  # allowed by the protocol: there is nothing to push and no session to end

    insights.add_routes(api, service, Mine, Readable)
    trials.add_routes(api, service, Mine, Member, full, wrong_stage)

    app.include_router(api)
    _serve_web(app, web_dir or PROJECT_ROOT / "web" / "dist")
    return app


def files_supported() -> set[str]:
    from anchorty.document_processing.loaders import SUPPORTED_EXTENSIONS

    return set(SUPPORTED_EXTENSIONS)


def _serve_web(app: FastAPI, folder: Path) -> None:
    """The built interface, if there is one. Unknown addresses get its start page, because it does its own routing."""

    @app.get("/{path:path}", include_in_schema=False)
    def web(path: str) -> Response:
        root = folder.resolve()
        if path.startswith("api/") or not (root / "index.html").is_file():
            raise HTTPException(404, "Not found")
        wanted = (root / path).resolve()
        if path and wanted.is_file() and wanted.is_relative_to(root):
            fixed = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
            return FileResponse(wanted, headers={"Cache-Control": fixed})
        return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})
