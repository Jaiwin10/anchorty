"""Runs queued work. Any number of workers can share the queue; a job whose worker dies is picked up by the next one.

  prepare       read the files, work out the clarifying questions
  requirements  turn the answers into requirements, check what the files can support
  recheck       the owner edited the topics: check the files against them again
  retest        a finished agent was changed: work out what of it still holds, then build
  trial         the tests of a finished agent, answered by another model
  build         everything else, resumable at any point

Running out of AI allowance pauses an agent and tries again by itself. A refused key also pauses it, until the owner acts.
Only a trial never pauses: its agent keeps working, so the trial ends with the reason and the owner can start it again.
"""

from __future__ import annotations

import os
import socket
import threading
import time
import uuid

from anchorty.evaluation.generator import EvalGenerationError
from anchorty.intake.interviewer import answers_from_defaults
from anchorty.llm import LLMAuthError, StructuredOutputError
from anchorty.llm.ratelimit import parse_duration
from anchorty.pipeline import BuildOptions, Factory, FactoryError
from anchorty.pipeline.factory import load_artifact
from anchorty.pipeline.halt import HALT_ERRORS, Halt, describe
from anchorty.pipeline.retest import prepare_retest
from anchorty.schemas.requirements import GroundingReport, IntakeAnalysis, Requirements
from anchorty.server import pages
from anchorty.server import service as sv
from anchorty.server.db import LEASE_S
from anchorty.server.providers import KEY_TROUBLE, NoKeyError
from anchorty.server.releases import freeze
from anchorty.server.service import Service
from anchorty.server.trials import run_trial
from anchorty.utils.logging import get_logger

log = get_logger("server.worker")

LONG = ("build", "trial")
SHORT = ("prepare", "requirements", "recheck", "retest")
_RANK = {"not_ready": 0, "ready_with_caveats": 1, "ready": 2}
MAX_ATTEMPTS = 5  # a job that keeps killing its worker is given up
RETRY_DELAYS_S = (120, 300, 900, 1800, 3600)
MAX_PAUSES = 48


class Worker:
    def __init__(self, service: Service, poll_s: float = 1.0):
        self.s = service
        self.name = f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"
        self.poll_s = poll_s
        self._stop = threading.Event()

    # ------------------------------------------------------------- running
    def run(self) -> None:
        """Until `stop`. Short jobs have threads of their own, so long builds never keep someone waiting for their questions."""
        slots = [LONG] * self.s.config.build_slots + [SHORT] * self.s.config.short_slots
        threads = [threading.Thread(target=self._loop, args=(kinds, i), daemon=True, name=f"worker-{i}") for i, kinds in enumerate(slots)]
        for t in threads:
            t.start()
        while not self._stop.is_set():
            try:
                self.s.tidy()
                pages.check_due(self.s, self._stop)
            except Exception:
                log.exception("Tidying up failed")
            self._stop.wait(300)

    def stop(self) -> None:
        self._stop.set()

    def _loop(self, kinds: tuple[str, ...], i: int) -> None:
        while not self._stop.is_set():
            try:
                if not self.step(kinds, f"{self.name}:{i}"):
                    self._stop.wait(self.poll_s)
            except Exception:
                log.exception("Worker loop error")
                self._stop.wait(5)

    def step(self, kinds: tuple[str, ...] = (*SHORT, *LONG), name: str | None = None) -> bool:
        """Take one job and see it through. False if there was nothing to do."""
        name = name or self.name
        job = self.s.db.claim_job(name, kinds)
        if job is None:
            return False
        done = threading.Event()

        def keep_lease() -> None:
            while not done.wait(LEASE_S / 4):
                self.s.db.renew_lease(job["id"], name)

        threading.Thread(target=keep_lease, daemon=True, name="lease").start()
        try:
            self._handle(job, name)
        finally:
            done.set()
        return True

    def _handle(self, job: dict, name: str) -> None:
        agent = self.s.db.owner(job["agent_id"])
        if agent is None:
            return
        if job["attempts"] > MAX_ATTEMPTS:
            self._end(job, name, sv.FAILED, {"code": "worker_lost"})
            return
        working = sv.WORKING[job["kind"]]
        if agent["stage"] != working:  # a paused agent trying again by itself
            self.s.db.set_stage(job["agent_id"], working)
            self.s.announce(job["agent_id"], working)
        if job["kind"] == "trial":
            self._trial(job, name, agent)
            return
        run_id = None
        try:
            settings, client = self.s.clients.for_agent(agent)
            factory = Factory(settings, self.s.store, client, should_stop=self._stopper(job, name))
            run_id = self.s.store.start_run(job["kind"], job["agent_id"])
            getattr(self, f"_{job['kind']}")(job, name, agent, factory, run_id)
        except NoKeyError:
            self._pause(job, name, {"code": "key_missing", "provider": agent["provider"]})
        except HALT_ERRORS as exc:
            self._halted(job, name, agent, describe(exc, job["kind"]))
        except Exception as exc:
            log.exception("Job %s of agent %s failed", job["kind"], job["agent_id"])
            self.s.store.add_event(run_id, "error", f"{type(exc).__name__}: {exc}", level="error", agent_id=job["agent_id"])
            self._end(job, name, sv.FAILED, {"code": _failure_code(exc)})
        finally:
            if run_id:
                self.s.store.finish_run(run_id, "finished")
                Factory._contexts.pop(run_id, None)
            if self.s.db.owner(job["agent_id"]) is None:  # deleted while this was running
                self.s.delete_agent(job["agent_id"], self.s.workspace(agent).root)

    def _stopper(self, job: dict, name: str):  # noqa: ANN202
        seen = {"at": 0.0, "go": True}

        def should_stop(_run_id: str) -> bool:
            if time.monotonic() - seen["at"] > 1:
                seen.update(at=time.monotonic(), go=self.s.db.may_continue(job["id"], name))
            return not seen["go"]

        return should_stop

    def _end(self, job: dict, name: str, stage: str, reason: dict | None = None, **then) -> None:  # noqa: ANN003
        if self.s.db.finish(job, name, stage, reason, **then):
            self.s.announce(job["agent_id"], stage, reason)

    # ---------------------------------------------------------- job kinds
    def _prepare(self, job: dict, name: str, agent: dict, factory: Factory, run_id: str) -> None:
        ws = self.s.workspace(agent)
        factory.read_scans(ws, run_id)
        analysis = factory.phase_intake(ws, agent["brief"], factory.documents(ws), run_id)
        if agent["unattended"] or not analysis.questions:
            self._end(job, name, sv.CHECKING, then="requirements", payload={"answers": {}}, files_tested=True)
        else:
            self._end(job, name, sv.QUESTIONS, files_tested=True)

    def _requirements(self, job: dict, name: str, agent: dict, factory: Factory, run_id: str) -> None:
        ws = self.s.workspace(agent)
        analysis = IntakeAnalysis.model_validate(load_artifact(ws, "intake_analysis.json"))
        answers = answers_from_defaults(analysis, job["payload"].get("answers", {}))
        factory.phase_requirements(ws, agent["brief"], factory.documents(ws), analysis, answers, run_id)
        if agent["unattended"]:
            self._end(job, name, sv.BUILDING, then="build")
        else:
            self._end(job, name, sv.REVIEW)

    def _recheck(self, job: dict, name: str, agent: dict, factory: Factory, run_id: str) -> None:
        ws = self.s.workspace(agent)
        factory.assess_grounding(ws, factory.documents(ws), Requirements.model_validate(load_artifact(ws, "requirements.json")), run_id)
        self._end(job, name, sv.REVIEW)

    def _retest(self, job: dict, name: str, agent: dict, factory: Factory, run_id: str) -> None:
        ws = self.s.workspace(agent)
        factory.read_scans(ws, run_id)
        prepare_retest(factory, ws, factory.documents(ws), run_id, self.s.store.start_run("build", ws.agent_id))
        self._end(job, name, sv.BUILDING, then="build", payload={k: v for k, v in job["payload"].items() if k == "auto"}, files_tested=True)

    def _trial(self, job: dict, name: str, agent: dict) -> None:
        """Whatever happens in a trial, the agent itself stays as it is."""
        trial = self.s.db.trial(job["payload"]["trial_id"])
        stopper = self._stopper(job, name)
        try:
            if trial:
                run_trial(self.s, agent, trial, lambda: stopper(""))
        except Exception as exc:
            if not isinstance(exc, NoKeyError):
                log.exception("Trial of agent %s failed", job["agent_id"])
            self.s.db.set_trial(trial["id"], "failed", {"code": "key_missing" if isinstance(exc, NoKeyError) else "internal_error"})  # type: ignore[index]
            self.s.store.add_event(None, "trial", f"{trial['model']} failed", agent_id=job["agent_id"],  # type: ignore[index]
                                   data={"type": "trial", "trial_id": trial["id"], "model": trial["model"], "status": "failed", "done": 0, "total": 0})  # type: ignore[index]
        self._end(job, name, sv.READY, job["payload"].get("reason"))

    def _build(self, job: dict, name: str, agent: dict, factory: Factory, run_id: str) -> None:
        ws = self.s.workspace(agent)
        if ws.checkpoints.get("build_request"):
            result = factory.resume(agent["agent_id"], extra_tokens=int(job["payload"].get("extra_tokens", 0)))
        else:
            req = Requirements.model_validate(load_artifact(ws, "requirements.json"))
            grounding = GroundingReport.model_validate(load_artifact(ws, "grounding_report.json"))
            result = factory.phase_build(ws, factory.documents(ws), req, grounding, run_id, BuildOptions(tournament=False))
        if result.status == "succeeded":
            if self.s.db.may_continue(job["id"], name):
                n = freeze(self.s, agent)
                if job["payload"].get("auto") and agent["release"] and _RANK[self._verdict(agent, n)] < _RANK[self._verdict(agent, agent["release"])]:
                    # nobody looked at this change yet, so it must not make things worse for visitors
                    self._end(job, name, sv.READY, {"code": "new_version_held_back", "version": n})
                    self.s.db.mark_files_changed(job["agent_id"])
                else:
                    self._end(job, name, sv.READY, release=n)
            return
        skipped = (load_artifact(ws, "scorecard.json") or {}).get("skipped_stages") if result.final_score is not None else None
        raw = skipped[0] if skipped else load_artifact(ws, "run_halt.json")
        self._halted(job, name, agent, Halt(**{k: v for k, v in raw.items() if k in Halt.__dataclass_fields__}))  # type: ignore[union-attr]

    def _verdict(self, agent: dict, n: int) -> str:
        return next((r["verdict"] for r in self.s.db.releases(agent["agent_id"]) if r["n"] == n), "not_ready")

    # ------------------------------------------------------------ stopping
    def _halted(self, job: dict, name: str, agent: dict, halt: Halt) -> None:
        if halt.kind == "cancelled":
            self._end(job, name, sv.STOPPED, {"code": "stopped_by_user"})
        elif halt.kind == "budget":
            self._end(job, name, sv.STOPPED, {"code": "token_budget_spent", "budget": self.s.settings.run_token_budget})
        elif KEY_TROUBLE.search(halt.detail):
            if agent["funding"] == "own":
                self.s.db.set_key_status(agent["user_id"], agent["provider"], "refused")
            self._pause(job, name, {"code": "key_refused", "provider": agent["provider"]})
        else:
            known = parse_duration(halt.retry_after)
            delay = known + 30 if known else RETRY_DELAYS_S[min(job["pauses"], len(RETRY_DELAYS_S) - 1)]
            code = "allowance_used_up" if halt.kind == "daily_quota" else "provider_unavailable"
            self._pause(job, name, {"code": code, "provider": agent["provider"]}, delay)

    def _pause(self, job: dict, name: str, reason: dict, delay_s: float | None = None) -> None:
        """With a delay the job goes back in the queue; without one it waits for its owner."""
        if delay_s is None or job["pauses"] >= MAX_PAUSES:
            self._end(job, name, sv.PAUSED, {**reason, "retry_at": None})
            return
        payload = {k: v for k, v in job["payload"].items() if k != "extra_tokens"}
        self._end(job, name, sv.PAUSED, {**reason, "retry_at": round(time.time() + delay_s)}, then=job["kind"], payload=payload,
                  delay_s=delay_s, pauses=job["pauses"] + 1)


def _failure_code(exc: Exception) -> str:
    if isinstance(exc, EvalGenerationError):
        return "too_little_material"
    if isinstance(exc, FactoryError) and "could be read" in str(exc):
        return "no_readable_files"
    if isinstance(exc, LLMAuthError):
        return "key_refused"
    if isinstance(exc, StructuredOutputError):
        return "model_answer_unusable"
    return "internal_error"
