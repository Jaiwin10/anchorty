"""Would another AI model do better? Its answers to the agent's own test questions say so.

The questions, the instructions and the judge stay the same; only the answering model changes. Visitors notice nothing:
switching is a separate step, and like every other change it goes live only after a retest.
"""

# No postponed annotations: FastAPI resolves `Mine` and `Member`, which only exist inside `add_routes`.
import re
import threading
from typing import Annotated

from fastapi import APIRouter, Path
from pydantic import BaseModel, Field, field_validator

from anchorty.document_processing.loaders import load_folder
from anchorty.evaluation.runner import EvalRunner
from anchorty.judging.judge import Judge
from anchorty.llm import RunContext, run_scope
from anchorty.pipeline.checkpoint import CaseLedger
from anchorty.pipeline.factory import load_artifact
from anchorty.pipeline.halt import HALT_ERRORS, describe
from anchorty.retrieval.index import index_fingerprint
from anchorty.runtime import AgentRuntime
from anchorty.schemas.agent import AgentDefinition
from anchorty.schemas.evals import CaseResult, EvalRun, EvalSet
from anchorty.server import service as sv
from anchorty.server.errors import ApiError, not_found
from anchorty.server.providers import KEY_TROUBLE
from anchorty.server.releases import serving
from anchorty.server.service import Service
from anchorty.server.views import final_run
from anchorty.utils.jsonx import stable_hash

_MODEL = re.compile(r"[A-Za-z0-9][\w./:@-]{1,119}")
MAX_KEPT = 20


class ModelIn(BaseModel):
    model: str = Field(..., max_length=120)

    @field_validator("model")
    @classmethod
    def _plain(cls, v: str) -> str:
        if not _MODEL.fullmatch(v):
            raise ValueError("not a model name")
        return v


class SwitchIn(ModelIn):
    model: str = Field("", max_length=120, description="Empty for the provider's usual model")

    @field_validator("model", mode="before")
    @classmethod
    def _usual(cls, v: object) -> object:
        return "" if v is None else v

    @field_validator("model")
    @classmethod
    def _plain(cls, v: str) -> str:
        return v and ModelIn._plain(v)


def _summary(run: dict) -> dict:
    results = run["results"]
    kinds = {"answerable": "answers", "edge": "tricky", "out_of_scope": "declines"}
    by_type: dict[str, dict] = {}
    for r in results:
        t = by_type.setdefault(kinds[r["category"]], {"total": 0, "passed": 0})
        t["total"] += 1
        t["passed"] += int(r["passed"])
    n = max(1, len(results))
    timed = [r["model_ms"] for r in results if r.get("model_ms")]  # not the time spent waiting for a rate limit, and not answers from the cache
    return {"score": run["score"], "pass_rate": run["pass_rate"], "by_type": by_type, "tokens_per_answer": round(sum(r["tokens"] for r in results) / n),
            "seconds_per_answer": round(sum(timed) / len(timed) / 1000, 2) if timed else None}


def run_trial(service: Service, agent: dict, trial: dict, should_stop) -> None:  # noqa: ANN001
    """Ask every test question of the current version with another model. Survives a restart like a build does."""
    db, ws = service.db, serving(service, agent)
    settings, client = service.clients.for_agent({**agent, "model": trial["model"]})
    definition = AgentDefinition.model_validate(load_artifact(ws, "agent_definition.json"))
    tests = EvalSet.model_validate(load_artifact(ws, "eval_set.json"))
    docs = load_folder(ws.documents_dir)
    k = definition.knowledge
    runtime = AgentRuntime(definition, docs, client, index_dir=ws.index_root / index_fingerprint([d for d in docs if d.ok], k.chunking, k.embedding))
    ledger = service.workspace(agent).root / "trials" / f"{stable_hash([trial['id'], trial['model']])}.jsonl"
    lock, done = threading.Lock(), {"n": 0}

    def tell(i: int, n: int, r: CaseResult) -> None:
        with lock:
            done["n"] = i
        service.store.add_event(None, "trial", f"{trial['model']} {i}/{n}", level="progress", agent_id=agent["agent_id"],
                                data={"type": "trial", "trial_id": trial["id"], "model": trial["model"], "status": "running", "done": i, "total": n})

    db.set_trial(trial["id"], "running")
    ctx = RunContext(run_id=None, stage="trial", token_budget=settings.run_token_budget, pin_roles={"agent", "judge"}, should_stop=should_stop)
    status, result = "done", None
    try:
        with run_scope(ctx):
            run: EvalRun = EvalRunner(Judge(client), settings.eval_concurrency, CaseLedger(ledger), tell).run(runtime, tests, iteration=0)
        old = {r["case_id"]: r["passed"] for r in (final_run(ws) or {"results": []})["results"]}
        result = {**_summary(run.model_dump(mode="json")), "tokens_used": ctx.tokens_used,
                  "better": [r.question for r in run.results if r.passed and old.get(r.case_id) is False],
                  "worse": [r.question for r in run.results if not r.passed and old.get(r.case_id)]}
    except HALT_ERRORS as exc:
        halt = describe(exc, "trial")
        if halt.kind == "cancelled":
            status = "stopped"
        elif KEY_TROUBLE.search(halt.detail):
            db.set_key_status(agent["user_id"], agent["provider"], "refused")
            status, result = "failed", {"code": "key_refused"}
        else:
            status, result = "failed", {"code": {"daily_quota": "allowance_used_up", "budget": "token_budget_spent"}.get(halt.kind, "provider_unavailable")}
    if status != "failed":
        ledger.unlink(missing_ok=True)
    db.set_trial(trial["id"], status, result)
    service.store.add_event(None, "trial", f"{trial['model']} {status}", agent_id=agent["agent_id"],
                            data={"type": "trial", "trial_id": trial["id"], "model": trial["model"], "status": status, "done": done["n"], "total": len(tests.cases)})


def add_routes(api: APIRouter, service: Service, Mine: object, Member: object, full, wrong_stage) -> None:  # noqa: ANN001, N803
    db = service.db

    def own_key(agent: dict) -> None:
        if agent["funding"] != "own":
            raise ApiError(402, "key_needed", "This runs on your own AI key. Add one and switch this agent to it.")

    def known_model(agent: dict, model: str) -> None:
        secret = db.key_secret(agent["user_id"], agent["provider"])
        if secret is None:
            raise ApiError(402, "key_needed", f"Add a {agent['provider']} key first.", provider=agent["provider"])
        if model not in service.clients.models(agent["provider"], secret):
            raise ApiError(422, "unknown_model", "Your key cannot use a model with this name.", model=model)

    @api.get("/keys/{provider}/models")
    def models(provider: Annotated[str, Path(max_length=20)], user: Member) -> list[str]:
        """The models a saved key can use."""
        secret = db.key_secret(user["id"], provider)
        if secret is None:
            raise not_found("key")
        return service.clients.models(provider, secret)

    @api.get("/agents/{agent_id}/trials")
    def trials(agent: Mine) -> dict:
        """The current version's own numbers, and what other models made of the same questions."""
        run = final_run(serving(service, agent)) if agent["release"] else None
        return {"current": {"model": (agent["release_model"] or ":").split(":", 1)[1] or None, **_summary(run)} if run else None,
                "trials": [{**t, "current_version": t["release"] == agent["release"]} for t in db.trials(agent["agent_id"])]}

    @api.post("/agents/{agent_id}/trials", status_code=201)
    def start(agent: Mine, body: ModelIn) -> dict:
        """Costs about as much as one round of tests."""
        if agent["stage"] != sv.READY or not agent["release"]:
            raise wrong_stage(agent)
        own_key(agent)
        known_model(agent, body.model)
        trial = db.add_trial(agent["agent_id"], agent["release"], body.model)
        if not db.begin(agent["agent_id"], (sv.READY,), sv.READY, "trial", {"trial_id": trial["id"], "reason": agent["reason"]}):
            db.drop_trial(trial["id"])
            raise ApiError(409, "busy", "This agent is busy with something else. Try again when it is done.")
        db.forget_old_trials(agent["agent_id"], MAX_KEPT)  # only now: a refused trial must not cost an old result
        return trial

    @api.put("/agents/{agent_id}/model")
    def switch(agent: Mine, body: SwitchIn) -> dict:
        """Use this model from the next retest on."""
        if agent["stage"] not in (sv.COLLECTING, sv.READY, sv.STOPPED, sv.FAILED):
            raise wrong_stage(agent)
        own_key(agent)
        if body.model:
            known_model(agent, body.model)
        db.set_model(agent["agent_id"], body.model)
        return full(db.agent(agent["agent_id"], agent["user_id"]))
