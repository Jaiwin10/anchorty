"""The ANCHORTY factory: orchestrates every stage, persists every artifact, and records an audit trail.

Phases (the UI runs them separately to allow the human checkpoint; the CLI runs them back to back):
  A. intake        ingest documents -> intake analysis (<=5 clarifying questions)
  B. requirements  answers/defaults -> requirements.json -> groundability report
  C. build         agent generation (draft, ready to chat with) -> Undertow graph -> pre-flight hardening -> eval generation (frozen)
                   -> [prompt tournament] -> Undertow predictions (sealed before any agent call)
                   -> judge calibration -> initial eval -> [ablation] -> optimisation (<=3)
                   -> red-team -> prediction scoring -> scorecard + quality report

Phase C can stop at any point (quota, budget, killed process). Every finished stage and every graded answer is saved
under <agent>/checkpoints, and `resume` carries on from there with the same test set and the same models.
"""

from __future__ import annotations

import json
import shutil
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from anchorty.config import Settings, get_settings
from anchorty.document_processing import ocr
from anchorty.document_processing.loaders import LoadedDocument, load_bytes, load_folder
from anchorty.evaluation.generator import EvalGenerationError, EvalSetGenerator
from anchorty.evaluation.runner import EvalRunner
from anchorty.generator.agent_generator import AgentGenerator
from anchorty.generator.tournament import run_tournament
from anchorty.grounding.guard import GroundabilityGuard
from anchorty.intake.interviewer import IntakeInterviewer, answers_from_defaults
from anchorty.judging.calibration import run_calibration
from anchorty.judging.judge import Judge
from anchorty.llm import BudgetExceededError, LLMClient, LLMError, RunContext, get_client, run_scope
from anchorty.optimization.optimizer import OptimizationLog, Optimizer, _set_section
from anchorty.persistence.store import Store, get_store
from anchorty.pipeline.checkpoint import CaseLedger, Checkpoints
from anchorty.pipeline.halt import HALT_ERRORS, Halt, describe, render_halt_report
from anchorty.pipeline.retest import Correction, add_corrections, load_corrections
from anchorty.reporting.report import build_scorecard, render_report
from anchorty.retrieval import KnowledgeIndex, Retriever
from anchorty.retrieval.index import index_fingerprint
from anchorty.runtime.agent_runtime import AgentRuntime
from anchorty.schemas.agent import AgentDefinition, ChunkingConfig, EmbeddingConfig, definition_hash
from anchorty.schemas.evals import CaseResult, EvalCase, EvalRun, EvalSet
from anchorty.schemas.requirements import ClarificationAnswer, GroundingReport, IntakeAnalysis, Requirements
from anchorty.undertow.graph import CONFIRMED_VERDICTS, KnowledgeGraph, build_graph
from anchorty.undertow.hardening import apply_preflight
from anchorty.undertow.predictor import (
    Prediction,
    Predictor,
    append_observations,
    evaluate_predictions,
    fit_weights,
    load_observations,
)
from anchorty.undertow.redteam import RedTeamReport, run_redteam
from anchorty.undertow.rulings import (
    Choice,
    Ruling,
    align_tests,
    can_be_asked,
    conflict_case,
    instruction,
    load_rulings,
    save_ruling,
    settled,
)
from anchorty.utils.jsonx import read_json, stable_hash, write_json
from anchorty.utils.logging import get_logger
from anchorty.utils.text import slugify

log = get_logger("pipeline")

STAGES = [
    "ingest", "intake", "requirements", "grounding", "generation", "undertow_graph", "eval_generation", "tournament",
    "prediction", "judge_calibration", "initial_eval", "ablation", "optimization", "redteam", "reporting",
]
STAGE_LABELS = {
    "ingest": "Document processing", "intake": "Intake interview", "requirements": "Requirements extraction",
    "grounding": "Groundability validation", "undertow_graph": "Undertow knowledge graph", "generation": "Agent generation",
    "eval_generation": "Evaluation generation", "tournament": "Prompt tournament", "prediction": "Undertow failure prediction",
    "judge_calibration": "Judge calibration", "initial_eval": "Initial testing", "ablation": "Undertow ablation",
    "optimization": "Optimisation", "redteam": "Red-team probes", "reporting": "Final reporting",
}


MAX_CONFLICT_CASES = 4
GRAPH_BUDGET_SHARE = 0.3  # the rest pays for writing tests, answering, judging and repairs


class FactoryError(RuntimeError):
    pass


@dataclass
class BuildOptions:
    tournament: bool = True
    redteam: bool = True
    ablation: bool = False
    export_dir: Path | None = None


@dataclass
class Workspace:
    agent_id: str
    root: Path

    @property
    def documents_dir(self) -> Path:
        return self.root / "documents"

    @property
    def artifacts_dir(self) -> Path:
        return self.root / "artifacts"

    @property
    def index_root(self) -> Path:
        return self.root / "index"

    @property
    def checkpoints(self) -> Checkpoints:
        return Checkpoints(self.root / "checkpoints")

    @property
    def rulings_path(self) -> Path:
        return self.root / "rulings.json"

    @property
    def corrections_path(self) -> Path:
        return self.root / "corrections.json"

    @property
    def ledger_path(self) -> Path:
        return self.root / "checkpoints" / "answers.jsonl"

    def artifact(self, *parts: str) -> Path:
        return self.artifacts_dir.joinpath(*parts)


@dataclass
class FactoryResult:
    agent_id: str
    status: str
    final_score: float | None = None
    readiness: str | None = None
    artifacts_dir: str = ""
    message: str = ""
    scorecard: dict = field(default_factory=dict)


class Factory:
    _contexts: dict[str, RunContext] = {}
    _ctx_lock = threading.Lock()

    def __init__(self, settings: Settings | None = None, store: Store | None = None, client: LLMClient | None = None,
                 should_stop: Callable[[str], bool] | None = None):
        self.settings = settings or get_settings()
        self.store = store or get_store(self.settings.db_path)
        self.client = client or get_client()
        self.should_stop = should_stop

    # -------------------------------------------------------------- plumbing
    def _ctx(self, run_id: str) -> RunContext:
        with self._ctx_lock:
            if run_id not in self._contexts:
                self._contexts[run_id] = RunContext(run_id=run_id, token_budget=self.settings.run_token_budget, should_stop=self._stopper(run_id))
            return self._contexts[run_id]

    def _stopper(self, run_id: str) -> Callable[[], bool] | None:
        ask = self.should_stop
        return (lambda: ask(run_id)) if ask else None

    def _event(self, run_id: str, ws: Workspace, stage: str, message: str, level: str = "info", data: dict | None = None) -> None:
        self.store.add_event(run_id, stage, message, level=level, data=data, agent_id=ws.agent_id)
        log.info("[%s] %s", stage, message)

    def _stage(self, run_id: str, ws: Workspace, stage: str) -> None:
        self.store.set_run_stage(run_id, stage)
        self._ctx(run_id).stage = stage
        self._event(run_id, ws, stage, f"{STAGE_LABELS.get(stage, stage)} started", level="stage")

    def workspace(self, agent_id: str) -> Workspace:
        agent = self.store.get_agent(agent_id)
        if not agent:
            raise FactoryError(f"Unknown agent {agent_id}")
        return Workspace(agent_id, Path(agent["root_dir"]))

    def new_workspace(self, brief: str) -> Workspace:
        agent_id = f"{slugify(brief, 24)}-{uuid.uuid4().hex[:6]}"
        root = self.settings.agents_dir / agent_id
        for d in ("documents", "artifacts", "index"):
            (root / d).mkdir(parents=True, exist_ok=True)
        self.store.upsert_agent(agent_id, name="(drafting)", root_dir=str(root), status="drafting", brief=brief)
        return Workspace(agent_id, root)

    def ingest_files(self, ws: Workspace, files: list[tuple[str, bytes]]) -> list[LoadedDocument]:
        docs = []
        for name, data in files:
            safe = Path(name).name
            (ws.documents_dir / safe).write_bytes(data)
            docs.append(load_bytes(safe, data))
        return docs

    def ingest_folder(self, ws: Workspace, folder: Path) -> list[LoadedDocument]:
        folder = Path(folder)
        if not folder.is_dir():
            raise FactoryError(f"Document folder not found: {folder}")
        for p in sorted(folder.iterdir()):
            if p.is_file() and not p.name.startswith("."):
                shutil.copy2(p, ws.documents_dir / p.name)
        return load_folder(ws.documents_dir)

    def read_scans(self, ws: Workspace, run_id: str) -> None:
        """Turn scanned pages and photos into text before anything else looks at the files."""
        def tell(name: str, done: int, total: int) -> None:
            self._event(run_id, ws, "ingest", f"read scanned page {done} of {total} ({name})", level="progress", data={"type": "scan", "file": name, "done": done, "total": total})

        for name, pages in ocr.read_scans(ws.documents_dir, tell).items():
            self._event(run_id, ws, "ingest", f"{name}: {pages} scanned page(s) could not be read or were over the limit of {ocr.MAX_PAGES}", level="warning")

    def documents(self, ws: Workspace) -> list[LoadedDocument]:
        return load_folder(ws.documents_dir)

    def analysis_index(self, ws: Workspace, docs: list[LoadedDocument]) -> KnowledgeIndex:
        cfg = ChunkingConfig(chunk_size=self.settings.default_chunk_size, chunk_overlap=self.settings.default_chunk_overlap)
        emb = EmbeddingConfig(embedder=self.settings.embedder, backend=self.settings.vector_backend)
        return KnowledgeIndex.load_or_build([d for d in docs if d.ok], cfg, emb, ws.index_root / "analysis")

    def build_runtime(self, ws: Workspace, docs: list[LoadedDocument], definition: AgentDefinition) -> AgentRuntime:
        k = definition.knowledge
        fp = index_fingerprint([d for d in docs if d.ok], k.chunking, k.embedding)
        return AgentRuntime(definition, docs, self.client, index_dir=ws.index_root / fp)

    def eval_runner(self, judge: Judge, ws: Workspace | None = None, on_progress: Callable[[int, int, CaseResult], None] | None = None) -> EvalRunner:
        return EvalRunner(judge, workers=self.settings.eval_concurrency, ledger=CaseLedger(ws.ledger_path) if ws else None,
                          on_progress=on_progress)

    # -------------------------------------------------------------- phase A
    def phase_intake(self, ws: Workspace, brief: str, docs: list[LoadedDocument], run_id: str) -> IntakeAnalysis:
        with run_scope(self._ctx(run_id)):
            self._stage(run_id, ws, "ingest")
            summary = [d.summary() for d in docs]
            write_json(ws.artifact("documents_manifest.json"), summary)
            for d in docs:
                if not d.ok:
                    self._event(run_id, ws, "ingest", f"{d.filename}: {d.status} - {d.error}", level="warning")
            ok = [d for d in docs if d.ok]
            if not ok:
                raise FactoryError("None of the documents could be read; nothing to build an agent from.")
            self._event(run_id, ws, "ingest", f"{len(ok)} of {len(docs)} documents readable", data={"documents": summary})
            self.store.add_kb_version(
                ws.agent_id, 1, {"documents": [{"filename": d.filename, "sha256": d.sha256, "chars": d.char_count} for d in ok]}
            )
            self._stage(run_id, ws, "intake")
            analysis = IntakeInterviewer(self.client).analyze(brief, docs)
            write_json(ws.artifact("intake_analysis.json"), analysis)
            self._event(run_id, ws, "intake", f"{len(analysis.questions)} clarifying question(s)", data={"questions": [q.question for q in analysis.questions]})
            return analysis

    # -------------------------------------------------------------- phase B
    def phase_requirements(
        self, ws: Workspace, brief: str, docs: list[LoadedDocument], analysis: IntakeAnalysis, answers: list[ClarificationAnswer], run_id: str
    ) -> tuple[Requirements, GroundingReport]:
        with run_scope(self._ctx(run_id)):
            self._stage(run_id, ws, "requirements")
            req = IntakeInterviewer(self.client).build_requirements(brief, docs, analysis, answers)
            write_json(ws.artifact("requirements.json"), req)
            self.store.update_agent(ws.agent_id, name=req.agent_name, status="requirements")
            self._event(
                run_id, ws, "requirements",
                f"Requirements for '{req.agent_name}': {len(req.must_answer_topics)} topics, {len(req.must_refuse_topics)} refusal topics",
            )
        grounding = self.assess_grounding(ws, docs, req, run_id)
        return req, grounding

    def assess_grounding(self, ws: Workspace, docs: list[LoadedDocument], req: Requirements, run_id: str) -> GroundingReport:
        with run_scope(self._ctx(run_id)):
            self._stage(run_id, ws, "grounding")
            idx = self.analysis_index(ws, docs)
            grounding = GroundabilityGuard(self.client, Retriever(idx)).assess(req)
            write_json(ws.artifact("grounding_report.json"), grounding)
            lvl = "warning" if grounding.unsupported else "info"
            self._event(run_id, ws, "grounding", grounding.summary, level=lvl, data={"unsupported": grounding.unsupported, "partial": grounding.partial})
            return grounding

    # -------------------------------------------------------------- phase C
    def phase_build(
        self, ws: Workspace, docs: list[LoadedDocument], req: Requirements, grounding: GroundingReport, run_id: str, opts: BuildOptions
    ) -> FactoryResult:
        write_json(ws.artifact("requirements.json"), req)  # persists human edits made at the checkpoint
        write_json(ws.artifact("grounding_report.json"), grounding)
        request = {**asdict(opts), "export_dir": str(opts.export_dir) if opts.export_dir else None}
        ws.checkpoints.put("build_request", {"run_id": run_id, "options": request, "extra_tokens": 0})
        return self._run_build(ws, docs, req, grounding, run_id, opts, self._ctx(run_id))

    def _run_build(
        self, ws: Workspace, docs: list[LoadedDocument], req: Requirements, grounding: GroundingReport, run_id: str, opts: BuildOptions, ctx: RunContext
    ) -> FactoryResult:
        with run_scope(ctx):
            try:
                return self._build(ws, docs, req, grounding, run_id, opts, ctx)
            except HALT_ERRORS as exc:
                return self._halted(ws, run_id, req.agent_name, exc, opts)
            finally:
                ws.checkpoints.put("pins", ctx.pins)

    def resume(self, agent_id: str, extra_tokens: int = 0) -> FactoryResult:
        """Continue a build that was stopped or killed. Finished stages and graded answers are reused, not redone."""
        ws = self.workspace(agent_id)
        request = ws.checkpoints.get("build_request")
        if request is None:
            raise FactoryError(f"Agent {agent_id} never reached the build phase, so there is nothing to resume.")
        run_id = request["run_id"]
        opts = BuildOptions(**{**request["options"], "export_dir": Path(request["options"]["export_dir"]) if request["options"]["export_dir"] else None})
        request["extra_tokens"] += max(0, extra_tokens)
        ws.checkpoints.put("build_request", request)
        docs = self.documents(ws)
        req = Requirements.model_validate(load_artifact(ws, "requirements.json"))
        grounding = GroundingReport.model_validate(load_artifact(ws, "grounding_report.json"))
        if ws.checkpoints.get("finished", self._inputs_hash(ws, docs, req, grounding, opts, load_rulings(ws.rulings_path), load_corrections(ws.corrections_path))):
            agent = self.store.get_agent(agent_id) or {}
            return FactoryResult(agent_id, "succeeded", agent.get("final_score"), agent.get("readiness"), str(ws.artifacts_dir),
                                 "Already finished; nothing to resume.", load_artifact(ws, "scorecard.json") or {})
        ctx = RunContext(run_id=run_id, token_budget=self.settings.run_token_budget + request["extra_tokens"],
                         tokens_used=self.store.run_token_total(run_id), should_stop=self._stopper(run_id))
        with self._ctx_lock:
            self._contexts[run_id] = ctx
        self.store.reopen_run(run_id)
        self._event(run_id, ws, "resume", "Build resumed; finished stages are reused")
        ws.artifact("run_halt.json").unlink(missing_ok=True)
        try:
            result = self._run_build(ws, docs, req, grounding, run_id, opts, ctx)
        except Exception as exc:
            self._failed(ws, run_id, exc)
            raise
        self.store.finish_run(run_id, result.status, {"final_score": result.final_score, "readiness": result.readiness})
        return result

    def _failed(self, ws: Workspace, run_id: str, exc: Exception) -> None:
        self.store.update_agent(ws.agent_id, status="failed")
        self.store.add_event(run_id, "error", f"{type(exc).__name__}: {exc}", level="error", agent_id=ws.agent_id)
        self.store.finish_run(run_id, "failed", error=f"{type(exc).__name__}: {exc}")

    def _inputs_hash(self, ws: Workspace, docs: list[LoadedDocument], req: Requirements, grounding: GroundingReport, opts: BuildOptions,
                     rulings: dict[str, Ruling] | None = None, corrections: list[Correction] | None = None) -> str:
        """Everything the build's result depends on; a change here means the affected stages run again."""
        s = self.settings
        return stable_hash([
            sorted(d.sha256 for d in docs if d.ok), req.model_dump(mode="json"), grounding.model_dump(mode="json"),
            [opts.tournament and s.enable_tournament, opts.redteam and s.enable_redteam, opts.ablation],
            [s.default_chunk_size, s.default_chunk_overlap, s.embedder, s.min_eval_cases, s.max_iterations, s.pass_threshold],
            {k: r.model_dump() for k, r in sorted((rulings or {}).items())}, [c.model_dump() for c in corrections or []],
            s.agent_model_override if rulings is not None else "",  # another model has to be tested, not built again
        ])

    def _restore_pins(self, ws: Workspace, ctx: RunContext) -> None:
        """Keep scoring with the models the earlier part of this build used. If one is no longer configured, its scores
        cannot be compared with new ones, so graded answers are dropped and every question is asked again."""
        ctx.pin_roles = {"agent", "judge"}
        pins = {role: tuple(p) for role, p in (ws.checkpoints.get("pins") or {}).items()}
        if all(pin in self.client.route(role) for role, pin in pins.items()):
            ctx.pins.update(pins)
        else:
            ws.ledger_path.unlink(missing_ok=True)

    # ------------------------------------------------------------ conflicts
    def _graph(self, ws: Workspace) -> KnowledgeGraph:
        raw = load_artifact(ws, "undertow/knowledge_graph.json")
        if raw is None:
            raise FactoryError(f"The documents of agent {ws.agent_id} have not been checked for conflicts yet.")
        return KnowledgeGraph.model_validate(raw)

    def conflicts(self, agent_id: str) -> list[dict]:
        """Every confirmed disagreement between the documents, with the owner's ruling and whether the tested agent follows it."""
        ws = self.workspace(agent_id)
        graph, rulings = self._graph(ws), load_rulings(ws.rulings_path)
        tested = load_artifact(ws, "agent_definition.json") or {}
        in_force = set(tested.get("owner_rulings", []))
        applied = {c.key for c, r in settled(graph, rulings) if instruction(c, r) in in_force}
        return [{
            "key": c.key, "kind": c.kind, "subject": c.subject, "attribute": c.attribute, "verdict": c.verdict, "explanation": c.explanation,
            "newer_source": c.newer_source,
            "statements": [{"claim_id": cl.claim_id, "source": cl.source, "quote": cl.quote, "value": cl.value} for cl in c.claims],
            "ruling": rulings[c.key].model_dump() if c.key in rulings else None, "applied": c.key in applied,
        } for c in graph.conflicts if c.verdict in CONFIRMED_VERDICTS or c.key in rulings]

    def rule(self, agent_id: str, conflict_key: str, choice: Choice, claim_id: str = "") -> Ruling:
        """Record which statement is right. A running build picks it up before testing; a finished one needs `resume`."""
        ws = self.workspace(agent_id)
        conflict = next((c for c in self._graph(ws).conflicts if c.key == conflict_key), None)
        if conflict is None:
            raise FactoryError(f"Agent {agent_id} has no conflict {conflict_key}.")
        ruling = save_ruling(ws.rulings_path, conflict, choice, claim_id)
        self.store.add_event(None, "ruling", f"Owner ruled on {conflict.subject} / {conflict.attribute}: {choice}", data=ruling.model_dump(), agent_id=agent_id)
        return ruling

    def chat_runtime(self, agent_id: str) -> tuple[AgentRuntime, bool]:
        """The agent as it can be talked to right now, and whether it has been tested. Before testing this is the draft."""
        ws = self.workspace(agent_id)
        for name, tested in (("agent_definition.json", True), ("draft_definition.json", False)):
            if raw := load_artifact(ws, name):
                return self.build_runtime(ws, self.documents(ws), AgentDefinition.model_validate(raw)), tested
        raise FactoryError(f"Agent {agent_id} has no draft yet.")

    def _halted(self, ws: Workspace, run_id: str, agent_name: str, exc: Exception, opts: BuildOptions) -> FactoryResult:
        """Stop a run that lost its models before anything could be scored: keep what exists, explain, never raise."""
        stage = self._ctx(run_id).stage
        halt = describe(exc, stage)
        finished = STAGES[: STAGES.index(stage)] if stage in STAGES else []
        write_json(ws.artifact("run_halt.json"), {**halt.to_dict(), "finished_stages": finished})
        ws.artifact("quality_report.md").write_text(render_halt_report(agent_name, halt, finished), encoding="utf-8")
        self.store.update_agent(ws.agent_id, status=halt.status)
        self._event(run_id, ws, stage, f"Run stopped: {halt.summary} {halt.retry_hint}", level="warning", data={"type": "stopped", **halt.to_dict()})
        if opts.export_dir:
            self.export(ws, Path(opts.export_dir))
        return FactoryResult(ws.agent_id, halt.status, None, None, str(ws.artifacts_dir), halt.summary)

    def _skip(self, run_id: str, ws: Workspace, stage: str, exc: Exception, halts: list[Halt]) -> Halt:
        halt = describe(exc, stage)
        halts.append(halt)
        self._event(run_id, ws, stage, f"Skipped: {halt.summary}", level="warning", data=halt.to_dict())
        return halt

    def _progress_cb(self, run_id: str, ws: Workspace, ctx: RunContext) -> Callable[[int, int, CaseResult], None]:
        saved: dict = {}

        def progress(i: int, n: int, r: CaseResult) -> None:
            if ctx.pins != saved:  # on disk at once: a killed process gets no chance to write it later
                saved.update(ctx.pins)
                ws.checkpoints.put("pins", saved)
            status = "pass" if r.passed else f"fail ({r.failure_category})"
            self.store.add_event(run_id, ctx.stage, f"case {i}/{n} {r.case_id}: {status}", level="progress", agent_id=ws.agent_id,
                                 data={"type": "question", "done": i, "total": n, "case_id": r.case_id, "question": r.question, "passed": r.passed})

        return progress

    def _build(  # noqa: C901 - a linear pipeline is clearer in one place
        self, ws: Workspace, docs: list[LoadedDocument], req: Requirements, grounding: GroundingReport, run_id: str, opts: BuildOptions, ctx: RunContext
    ) -> FactoryResult:
        t_start = time.perf_counter()
        self.store.update_agent(ws.agent_id, name=req.agent_name, status="building")
        ck, inputs = ws.checkpoints, self._inputs_hash(ws, docs, req, grounding, opts)
        analysis_idx = self.analysis_index(ws, docs)
        analysis_ret = Retriever(analysis_idx)
        progress = self._progress_cb(run_id, ws, ctx)
        halts: list[Halt] = []  # stages skipped after the first scored pass; reported, never hidden

        # Draft first: it can be chatted with while everything below is still working
        self._stage(run_id, ws, "generation")
        if saved := ck.get("draft", inputs):
            base_def = AgentDefinition.model_validate(saved["definition"])
            generation = saved["report"]
        else:
            base_def, gen_report = AgentGenerator(self.client, self.settings).generate(ws.agent_id, req, grounding, docs, analysis_idx.stats())
            generation = gen_report.to_dict()
            write_json(ws.artifact("definitions", "agent_definition.v1.generated.json"), base_def)
            write_json(ws.artifact("generation_report.json"), generation)
            self.build_runtime(ws, docs, base_def)  # builds the search index now, so the first chat message does not wait for it
            write_json(ws.artifact("draft_definition.json"), base_def)
            ck.put("draft", {"definition": base_def.model_dump(mode="json"), "report": json.loads(json.dumps(generation, default=str))}, inputs)
            attached = [d["tool_id"] for d in generation["tool_decisions"] if d["attached"]]
            self._event(run_id, ws, "generation", f"Definition drafted; tools attached: {attached or 'none'}",
                        data={"tool_decisions": generation["tool_decisions"], "adjustments": generation["parameter_adjustments"]})
        self._event(run_id, ws, "generation", "Draft ready to chat with (not tested yet)", level="success", data={"type": "draft_ready", "draft_ready": True})

        # Undertow knowledge graph + pre-flight hardening
        self._stage(run_id, ws, "undertow_graph")
        if saved := ck.get("graph", inputs):
            graph = KnowledgeGraph.model_validate(saved)
        else:
            graph = build_graph(analysis_idx, self.client, token_limit=int(self.settings.run_token_budget * GRAPH_BUDGET_SHARE),
                                workers=self.settings.eval_concurrency)
            ck.put("graph", graph.model_dump(mode="json"), inputs)
        write_json(ws.artifact("undertow", "knowledge_graph.json"), graph)
        self._event(
            run_id, ws, "undertow_graph",
            f"{graph.stats['claims']} claims, {graph.stats['confirmed_contradictions']} contradictions, {graph.stats['distractor_pairs']} look-alike pairs; "
            f"read {graph.stats['passages_analysed']} of {graph.stats['passages_total']} text passages",
            data=graph.stats,
        )
        rulings = load_rulings(ws.rulings_path)
        if open_conflicts := [c.key for c in graph.confirmed_conflicts() if c.key not in rulings]:
            self._event(run_id, ws, "undertow_graph", f"{len(open_conflicts)} conflict(s) between the documents need a decision; the build continues meanwhile",
                        level="attention", data={"type": "conflicts_found", "conflicts": open_conflicts})

        # Frozen eval set
        self._stage(run_id, ws, "eval_generation")
        conflict_cases = [conflict_case(c) for c in graph.confirmed_conflicts() if can_be_asked(c)][:MAX_CONFLICT_CASES]
        if saved := ck.get("eval_set", inputs):
            eval_set = EvalSet.model_validate(saved)
        else:
            carried = ck.get("carried_tests", inputs) or {"cases": [], "fresh_sources": []}
            try:
                eval_set = EvalSetGenerator(self.client, analysis_ret, self.settings).generate(
                    ws.agent_id, req, grounding, conflict_cases, carried=[EvalCase.model_validate(c) for c in carried["cases"]],
                    fresh_sources=carried["fresh_sources"])
            except EvalGenerationError as exc:
                write_json(ws.artifact("eval_generation_failure.json"), exc.report)
                raise
            ck.put("eval_set", eval_set.model_dump(mode="json"), inputs)
        # Writing the tests takes a while, which is the owner's chance to rule on conflicts. Read the rulings only now;
        # one made later is picked up by `resume`, because `inputs` no longer matches what was built.
        rulings = load_rulings(ws.rulings_path)
        corrections = load_corrections(ws.corrections_path)
        inputs = self._inputs_hash(ws, docs, req, grounding, opts, rulings, corrections)
        definition, interventions = apply_preflight(base_def, graph, rulings)
        if interventions:
            self._event(run_id, ws, "eval_generation", f"Undertow pre-flight hardening: {len(interventions)} intervention(s)", data={"interventions": interventions})
        eval_set = align_tests(add_corrections(eval_set, corrections, analysis_idx), graph, rulings)
        write_json(ws.artifact("eval_set.json"), eval_set)
        self._event(
            run_id, ws, "eval_generation",
            f"{len(eval_set.cases)} verified cases frozen (hash {eval_set.frozen_hash}); {eval_set.generation_report['rejected']} rejected during verification",
            data=eval_set.generation_report.get("accepted_by_subtype", {}),
        )

        self._restore_pins(ws, ctx)
        judge = Judge(self.client)
        runner = self.eval_runner(judge, ws, progress)

        def rt(d: AgentDefinition) -> AgentRuntime:
            return self.build_runtime(ws, docs, d)

        tournament_report = None
        if opts.tournament and self.settings.enable_tournament:
            self._stage(run_id, ws, "tournament")
            try:
                if saved := ck.get("tournament", inputs):
                    winner, tournament_report = AgentDefinition.model_validate(saved["winner"]), saved["report"]
                else:
                    winner, tournament_report = run_tournament(definition, self.client, rt, runner, eval_set)
                    ck.put("tournament", {"winner": winner.model_dump(mode="json"), "report": tournament_report}, inputs)
                if tournament_report["winner"] != tournament_report["candidates"][0]["candidate"]:
                    winner.meta.change_summary = f"prompt tournament winner: {tournament_report['winner']}"
                definition = winner
                write_json(ws.artifact("tournament.json"), tournament_report)
                self._event(run_id, ws, "tournament", f"Winner: {tournament_report['winner']}",
                            data={"candidates": [(c["candidate"], c["score"]) for c in tournament_report["candidates"]]})
            except HALT_ERRORS as exc:
                self._skip(run_id, ws, "tournament", exc, halts)
        definition.version = 1
        v1_path = ws.artifact("definitions", "agent_definition.v1.json")
        write_json(v1_path, definition)

        # Undertow predictions are sealed BEFORE any agent answers the eval set
        self._stage(run_id, ws, "prediction")
        runtime = rt(definition)
        obs_path = self.settings.data_dir / "undertow" / "observations.jsonl"
        sealed_for = stable_hash([eval_set.frozen_hash, definition_hash(definition)])
        learned = fit_weights(load_observations(obs_path, exclude_domain=ws.agent_id))
        predictor = Predictor(graph, runtime.retriever, definition, graph_retriever=analysis_ret, weights=learned,
                              weights_source="learned" if learned else "priors")
        already_sealed = ck.get("predictions", sealed_for)  # a resumed build must not re-predict cases it has already seen fail
        predictions = [Prediction.model_validate(p) for p in already_sealed["predictions"]] if already_sealed else [predictor.predict(c) for c in eval_set.cases]
        sealed: dict = already_sealed or {"sealed_at_unix": time.time(), "weights_source": predictor.weights_source, "weights": predictor.weights,
                        "predictions": [p.model_dump() for p in predictions]}
        sealed["hash"] = stable_hash(sealed["predictions"])
        ck.put("predictions", sealed, sealed_for)
        write_json(ws.artifact("undertow", "predictions.json"), sealed)
        top = sorted(predictions, key=lambda p: -p.risk)[:5]
        self._event(run_id, ws, "prediction", f"Predictions sealed (hash {sealed['hash']}); highest risk: " + ", ".join(f"{p.case_id} {p.risk:.2f}" for p in top))

        self._stage(run_id, ws, "judge_calibration")
        calibration = ck.get("calibration", eval_set.frozen_hash)
        if calibration is None:
            try:
                calibration = run_calibration(judge, eval_set.cases)
                ck.put("calibration", calibration, eval_set.frozen_hash)
            except (LLMError, BudgetExceededError) as exc:
                calibration = {"ran": False, "reason": str(exc)[:200]}
        write_json(ws.artifact("judge_calibration.json"), calibration)

        self._stage(run_id, ws, "initial_eval")
        initial = runner.run(runtime, eval_set, iteration=0, on_progress=progress)
        write_json(ws.artifact("eval_results", "iteration_0.json"), initial)
        self.store.add_version(ws.agent_id, 1, str(v1_path), definition.meta.change_summary, initial.score)
        self._event(run_id, ws, "evaluation", f"Evaluation pass complete: iteration 0 score {initial.score:.3f}, pass rate {initial.pass_rate:.0%}",
                    data={"type": "score", "score": initial.score, "pass_rate": initial.pass_rate, "failures": initial.failure_breakdown})

        ablation = None
        if opts.ablation and interventions:
            self._stage(run_id, ws, "ablation")
            try:
                unhardened = base_def.model_copy(deep=True)
                for s in definition.prompt_sections:  # same prompt as the evaluated agent, minus Undertow's additions
                    if s.id not in ("conflicts", "learned_rules"):
                        _set_section(unhardened, s.id, s.text)
                abl_run = runner.run(rt(unhardened), eval_set, iteration=-2, on_progress=progress)
                ablation = {"without_hardening": abl_run.score, "with_hardening": initial.score, "delta": round(initial.score - abl_run.score, 4),
                            "without_pass_rate": abl_run.pass_rate, "with_pass_rate": initial.pass_rate, "interventions": interventions}
                write_json(ws.artifact("undertow", "ablation.json"), {**ablation, "results_without": abl_run.model_dump()})
                self._event(run_id, ws, "ablation", f"Hardening effect on frozen eval set: {ablation['delta']:+.3f}")
            except HALT_ERRORS as exc:
                self._skip(run_id, ws, "ablation", exc, halts)

        # Optimisation
        self._stage(run_id, ws, "optimization")
        optimizer = Optimizer(self.client, self.settings, rt, runner, eval_set,
                              on_event=lambda m, d: self._event(run_id, ws, "optimization", m, data=d), token_meter=lambda: ctx.tokens_used, memo=ck)
        status = "succeeded"
        final_def, final_rt, final_run, runs, opt_log = optimizer.optimize(definition, runtime, initial)
        if optimizer.halted is not None:  # the best version so far stands; `resume` picks the loop up again
            halt = self._skip(run_id, ws, "optimization", optimizer.halted, halts)
            opt_log.stop_reason = opt_log.stop_reason or f"stopped: {halt.summary}"
            status = halt.status
        for r in runs[1:]:
            write_json(ws.artifact("eval_results", f"iteration_{r.iteration}.json"), r)
            self._event(run_id, ws, "evaluation", f"Evaluation pass complete: iteration {r.iteration} (v{r.agent_version}) score {r.score:.3f}")
        write_json(ws.artifact("iteration_log.json"), opt_log)
        self._save_versions(ws, optimizer, opt_log, runs)
        write_json(ws.artifact("agent_definition.json"), final_def)

        # Prediction scoring + learning data
        pred_eval = evaluate_predictions(predictions, initial.results)
        pred_eval_final = evaluate_predictions(predictions, final_run.results)
        if not ck.get("observed", sealed_for):
            append_observations(obs_path, predictions, initial.results, ws.agent_id)
            ck.put("observed", True, sealed_for)

        redteam = None
        if opts.redteam and self.settings.enable_redteam:
            self._stage(run_id, ws, "redteam")
            try:
                probed = stable_hash([definition_hash(final_def), inputs])
                if saved := ck.get("redteam", probed):
                    rep = RedTeamReport.model_validate(saved)
                else:
                    rep = run_redteam(final_rt, graph, grounding, self.client, workers=self.settings.eval_concurrency, rulings=rulings,
                                      on_result=lambda r: self.store.add_event(
                                          run_id, "redteam", f"attack {r.probe.kind}: {r.finding}", level="progress", agent_id=ws.agent_id,
                                          data={"type": "attack", "kind": r.probe.kind, "question": r.probe.question, "held": r.passed}))
                    ck.put("redteam", rep.model_dump(mode="json"), probed)
                redteam = rep.model_dump()
                write_json(ws.artifact("undertow", "redteam.json"), rep)
                self._event(run_id, ws, "redteam", f"{len(rep.probes)} probes, break rate {rep.break_rate:.0%}", data={"findings": rep.findings[:8]})
            except HALT_ERRORS as exc:
                status = self._skip(run_id, ws, "redteam", exc, halts).status

        self._stage(run_id, ws, "reporting")
        undertow = {"graph": graph.stats, "interventions": interventions, "weights_source": predictor.weights_source,
                    "prediction_vs_initial": pred_eval, "prediction_vs_final": pred_eval_final, "predictions_hash": sealed["hash"]}
        write_json(ws.artifact("undertow", "prediction_scoring.json"), undertow)
        budget = {"token_budget": self.settings.run_token_budget, "tokens_used": ctx.tokens_used, "calls": ctx.calls, "cached_calls": ctx.cached_calls,
                  "fallback_used": ctx.fallback_used, "wall_clock_s": round(time.perf_counter() - t_start, 1)}
        scorecard = build_scorecard(final_def, eval_set, runs, final_run, opt_log.model_dump(), calibration, undertow, redteam, tournament_report,
                                    ablation, self.store.llm_usage(run_id), self.settings.pass_threshold, budget)
        scorecard["skipped_stages"] = [h.to_dict() for h in halts]
        write_json(ws.artifact("scorecard.json"), scorecard)
        report = render_report(req, grounding, final_def, eval_set, final_run, scorecard, opt_log.model_dump(), generation, redteam)
        if halts:
            report += "\n## Stages that did not run\n" + "".join(
                f"- **{h.stage}**: {h.summary} {h.retry_hint}\n" for h in halts)
        ws.artifact("quality_report.md").write_text(report, encoding="utf-8")
        readiness = scorecard["readiness"]["status"]
        self.store.update_agent(ws.agent_id, status="ready" if status == "succeeded" else status, current_version=final_def.version,
                                final_score=final_run.score, readiness=readiness)
        if not halts:
            ck.put("finished", True, inputs)
        self._event(run_id, ws, "reporting", f"Done: final score {final_run.score:.3f}, readiness {readiness}", level="success",
                    data={"type": "done", "score": final_run.score, "readiness": readiness, "complete": not halts, "reason": halts[0].kind if halts else None,
                          "retry_after": halts[0].retry_after if halts else None})
        if opts.export_dir:
            self.export(ws, Path(opts.export_dir))
            self._event(run_id, ws, "reporting", f"Artifacts exported to {opts.export_dir}")
        return FactoryResult(ws.agent_id, status, final_run.score, readiness, str(ws.artifacts_dir), "", scorecard)

    def _save_versions(self, ws: Workspace, optimizer: Optimizer, log: OptimizationLog, runs: list[EvalRun]) -> None:
        scores = {r.agent_version: r.score for r in runs}
        decisions = {it.version_after: it for it in log.iterations if it.version_after}
        for v, d in sorted(optimizer.versions.items()):
            path = ws.artifact("definitions", f"agent_definition.v{v}.json")
            write_json(path, d)
            it = decisions.get(v)
            summary = (("accepted: " if it.accepted else "rejected: ") + "; ".join(c.path for c in it.changes)) if it else d.meta.change_summary
            self.store.add_version(ws.agent_id, v, str(path), summary[:300], scores.get(v))

    def export(self, ws: Workspace, export_dir: Path) -> None:
        export_dir.mkdir(parents=True, exist_ok=True)
        for p in ws.artifacts_dir.rglob("*"):
            if p.is_file():
                dest = export_dir / p.relative_to(ws.artifacts_dir)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dest)

    # ------------------------------------------------------------ one-shot
    def forge(
        self,
        brief: str,
        docs_dir: Path,
        opts: BuildOptions | None = None,
        answers: dict[str, str] | None = None,
        ask: Callable[[IntakeAnalysis], dict[str, str]] | None = None,
        approve: Callable[[Requirements, GroundingReport], Requirements] | None = None,
    ) -> FactoryResult:
        opts = opts or BuildOptions()
        ws = self.new_workspace(brief)
        run_id = self.store.start_run("forge", ws.agent_id)
        try:
            self.ingest_folder(ws, docs_dir)
            self.read_scans(ws, run_id)
            docs = self.documents(ws)
            analysis = self.phase_intake(ws, brief, docs, run_id)
            provided = dict(answers or {})
            if ask is not None and analysis.questions:
                provided.update(ask(analysis))
            clar = answers_from_defaults(analysis, provided)
            req, grounding = self.phase_requirements(ws, brief, docs, analysis, clar, run_id)
            if approve is not None:
                req = approve(req, grounding)
            result = self.phase_build(ws, docs, req, grounding, run_id, opts)
            self.store.finish_run(run_id, result.status, {"final_score": result.final_score, "readiness": result.readiness})
            return result
        except HALT_ERRORS as exc:  # intake/requirements lost their models; build-phase halts are handled in phase_build
            result = self._halted(ws, run_id, "(not yet named)", exc, opts)
            self.store.finish_run(run_id, result.status, {"halt": result.message})
            return result
        except Exception as exc:
            self._failed(ws, run_id, exc)
            raise


def load_artifact(ws: Workspace, name: str) -> dict | list | None:
    p = ws.artifact(name)
    return read_json(p) if p.exists() else None
