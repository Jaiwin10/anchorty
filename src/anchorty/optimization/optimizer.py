"""Module 6 - Critic-optimizer loop.

run evals -> every failure already carries a category (retrieval_miss / prompt_defect / hallucination /
wrong_refusal) from the judge -> diagnose each category with evidence -> apply TARGETED patches only to the
component responsible -> re-run the SAME frozen eval set -> keep the change only if the score did not drop.

Invariants:
  * at most `max_iterations` (<=3) optimisation iterations after the initial evaluation;
  * the eval set hash is checked before every re-run (the optimiser cannot move the goalposts);
  * prompt edits may not leak expected answers (numbers from failing cases) into the prompt;
  * grounding and refusal hard rules can be strengthened but never removed;
  * every change is logged with before/after, reason and the failing cases it targets.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from typing import Any, Protocol

from pydantic import BaseModel, Field

from anchorty.config import Settings
from anchorty.evaluation.runner import EvalRunner
from anchorty.llm import (
    BudgetExceededError,
    ChatMessage,
    LLMClient,
    LLMError,
    LLMRequestError,
    LLMUnavailableError,
    RunCancelledError,
    StructuredOutputError,
)
from anchorty.runtime.agent_runtime import AgentRuntime
from anchorty.schemas.agent import SECTION_ORDER, AgentDefinition, PromptSection, definition_hash
from anchorty.schemas.evals import CaseResult, EvalRun, EvalSet
from anchorty.utils.jsonx import stable_hash
from anchorty.utils.prompts import render_prompt
from anchorty.utils.text import fact_support, numbers, quote_in_text, truncate

STRICT_NUMBERS_RULE = (
    "Before answering, check that every number, date, amount, name and code you write appears in the EVIDENCE "
    "or a tool result. If it does not, leave it out or say the documents do not state it."
)
CONFLICT_RULE = "When passages give different values for the same thing, state each value with its source instead of choosing one."
PROMPT_EDITABLE = ["citations", "format", "conflicts", "scope", "learned_rules"]
REFUSAL_EDITABLE = ["scope", "refusals", "learned_rules"]


class Change(BaseModel):
    component: str
    path: str
    before: object | None = None
    after: object | None = None
    reason: str
    addresses_cases: list[str] = Field(default_factory=list)
    signature: str = ""


class IterationRecord(BaseModel):
    iteration: int
    version_before: int
    version_after: int | None
    failed_case_ids: list[str]
    failure_categories: dict[str, int]
    diagnosis: list[dict]
    previous_config: dict
    changes: list[Change]
    score_before: float
    score_after: float | None
    pass_rate_before: float
    pass_rate_after: float | None
    accepted: bool
    decision: str
    fixed_cases: list[str] = Field(default_factory=list)
    regressed_cases: list[str] = Field(default_factory=list)
    remaining_failures: list[str] = Field(default_factory=list)
    tokens_used: int = 0
    duration_s: float = 0.0


class OptimizationLog(BaseModel):
    max_iterations: int
    eval_set_hash: str
    initial_score: float
    final_score: float
    best_version: int
    iterations: list[IterationRecord] = Field(default_factory=list)
    stop_reason: str = ""


class _PromptEdit(BaseModel):
    section_id: str
    new_text: str
    rationale: str = ""
    addresses_cases: list[str] = Field(default_factory=list)


def config_snapshot(d: AgentDefinition) -> dict:
    return {
        "version": d.version,
        "retrieval": d.knowledge.retrieval.model_dump(),
        "chunking": d.knowledge.chunking.model_dump(),
        "section_lengths": {s.id: len(s.text) for s in d.prompt_sections},
        "unsupported_topics": list(d.refusal_policy.unsupported_topics),
        "must_refuse_topics": list(d.refusal_policy.must_refuse_topics),
        "tools": [t.tool_id for t in d.tools],
    }


def _set_section(d: AgentDefinition, sid: str, text: str) -> None:
    from anchorty.generator.agent_generator import SECTION_TITLES

    existing = d.section(sid)
    if existing:
        existing.text = text[:4000]
    else:
        d.prompt_sections.append(PromptSection(id=sid, title=SECTION_TITLES.get(sid, sid.title()), text=text[:4000]))
    d.prompt_sections.sort(key=lambda s: SECTION_ORDER.index(s.id))


def _loss(exc: LLMError) -> str:
    if isinstance(exc, RunCancelledError):
        return "cancelled by the user"
    return "token budget exhausted" if isinstance(exc, BudgetExceededError) else "models unavailable"


def _topic_of(characteristics: str) -> str:
    if "Topic:" not in characteristics:
        return ""
    return characteristics.split("Topic:", 1)[1].split(".")[0].strip()


_LOST_MODELS = (BudgetExceededError, LLMUnavailableError, LLMRequestError)


class Memo(Protocol):
    def get(self, key: str, fingerprint: str = "") -> Any | None: ...

    def put(self, key: str, value: Any, fingerprint: str = "") -> None: ...


class Optimizer:
    def __init__(
        self,
        client: LLMClient,
        settings: Settings,
        build_runtime: Callable[[AgentDefinition], AgentRuntime],
        runner: EvalRunner,
        eval_set: EvalSet,
        on_event: Callable[[str, dict], None] | None = None,
        token_meter: Callable[[], int] | None = None,
        memo: Memo | None = None,
    ):
        self.client = client
        self.settings = settings
        self.build_runtime = build_runtime
        self.runner = runner
        self.eval_set = eval_set
        self.frozen_hash = eval_set.frozen_hash
        self.on_event = on_event or (lambda msg, data: None)
        self.token_meter = token_meter or (lambda: 0)
        self.memo = memo
        self.halted: LLMError | None = None  # why the loop lost its models, if it did
        self.rejected_signatures: set[str] = set()
        self.cases = {c.case_id: c for c in eval_set.cases}
        self.versions: dict[int, AgentDefinition] = {}  # every definition evaluated, accepted or not

    # ------------------------------------------------------------ diagnosis
    def _locate_chunks(self, runtime: AgentRuntime, case_id: str) -> list[str]:
        case = self.cases[case_id]
        found = []
        for src in case.expected_sources:
            for ch in runtime.index.chunks_for_source(src):
                quote_hit = any(q and quote_in_text(q, ch.text, threshold=0.8) for q in case.supporting_quotes)
                fact_hit = bool(case.expected_facts) and sum(fact_support(f, ch.text) >= 0.75 for f in case.expected_facts) >= max(1, len(case.expected_facts) // 2)
                if quote_hit or fact_hit:
                    found.append(ch.chunk_id)
        return found

    def _diagnose_retrieval(self, runtime: AgentRuntime, misses: list[CaseResult]) -> list[dict]:
        cfg = runtime.definition.knowledge.retrieval
        out = []
        for r in misses:
            case = self.cases[r.case_id]
            ids = self._locate_chunks(runtime, r.case_id)
            ranks = runtime.retriever.rank_of(case.question, ids, cfg) if ids else {}
            best_rank = min((v for v in ranks.values() if v), default=None)
            qv = runtime.index.embed_query(case.question)
            sims = [float(runtime.index.embeddings[runtime.index._by_id[i]] @ qv) for i in ids]
            best_sim = max(sims, default=None)
            if not ids:
                cause = "answer text not contained in any single chunk (chunking split it)"
            elif best_rank is None or best_rank > 20:
                cause = "relevant chunk ranks too low (vocabulary mismatch)"
            elif best_sim is not None and best_sim < cfg.min_score and best_rank <= cfg.top_k + 3:
                cause = "relevant chunk filtered by similarity threshold"
            elif best_rank > cfg.top_k:
                cause = f"relevant chunk at rank {best_rank}, beyond top_k={cfg.top_k}"
            else:
                cause = "relevant chunk crowded out (per-document cap or diversity)"
            out.append(
                {
                    "case_id": r.case_id, "category": "retrieval_miss", "relevant_chunks": ids[:3], "best_rank": best_rank,
                    "best_similarity": round(best_sim, 3) if best_sim is not None else None, "cause": cause, "subtype": r.subtype,
                }
            )
        return out

    # -------------------------------------------------------------- patches
    def _retrieval_changes(self, d: AgentDefinition, diags: list[dict]) -> list[Change]:
        cfg = d.knowledge.retrieval
        ch = d.knowledge.chunking
        changes: list[Change] = []
        beyond = [x for x in diags if "beyond top_k" in x["cause"] and x["best_rank"] and x["best_rank"] <= 20]
        threshold = [x for x in diags if "threshold" in x["cause"]]
        mismatch = [x for x in diags if "vocabulary" in x["cause"]]
        split = [x for x in diags if "chunking split" in x["cause"]]
        crowded = [x for x in diags if "crowded" in x["cause"] or x["subtype"] == "multi_doc"]

        def add(component: str, path: str, before, after, reason: str, cases: list[str]) -> None:  # noqa: ANN001
            sig = f"{path}={after}"
            if before == after or sig in self.rejected_signatures:
                return
            changes.append(Change(component=component, path=path, before=before, after=after, reason=reason, addresses_cases=cases, signature=sig))

        if beyond:
            needed = max(x["best_rank"] for x in beyond)
            new_k = max(cfg.top_k + 1, min(10, cfg.top_k + 3, needed))
            add("retrieval", "knowledge.retrieval.top_k", cfg.top_k, new_k,
                f"relevant chunks ranked {sorted(x['best_rank'] for x in beyond)} but top_k was {cfg.top_k}", [x["case_id"] for x in beyond])
        if threshold:
            lowest = min(x["best_similarity"] for x in threshold)
            add("retrieval", "knowledge.retrieval.min_score", cfg.min_score, round(max(0.05, lowest - 0.03), 2),
                f"relevant chunks scored {lowest:.2f}, below min_score {cfg.min_score}", [x["case_id"] for x in threshold])
        if mismatch and cfg.mode != "hybrid":
            add("retrieval", "knowledge.retrieval.mode", cfg.mode, "hybrid", "vocabulary mismatch: add BM25 lexical matching", [x["case_id"] for x in mismatch])
        elif mismatch and not cfg.query_expansion:
            add("retrieval", "knowledge.retrieval.query_expansion", False, True,
                "questions use different words than the documents: expand queries with official terms", [x["case_id"] for x in mismatch])
        if split and ch.chunk_size > 450:
            new_size = max(400, int(ch.chunk_size * 0.75))
            add("chunking", "knowledge.chunking.chunk_size", ch.chunk_size, new_size,
                "answers were split across chunk boundaries: smaller chunks", [x["case_id"] for x in split])
            add("chunking", "knowledge.chunking.chunk_overlap", ch.chunk_overlap, min(new_size // 4, ch.chunk_overlap + 60),
                "more overlap keeps facts that straddle boundaries together", [x["case_id"] for x in split])
        if crowded and cfg.max_chunks_per_doc > 2:
            add("retrieval", "knowledge.retrieval.max_chunks_per_doc", cfg.max_chunks_per_doc, max(2, cfg.top_k // 2),
                "one document crowded out the others: cap chunks per document", [x["case_id"] for x in crowded])
        return changes

    def _hallucination_changes(self, d: AgentDefinition, fails: list[CaseResult]) -> list[Change]:
        changes: list[Change] = []
        g = d.section("grounding")
        if g is not None and STRICT_NUMBERS_RULE not in g.text and "grounding+=strict_numbers" not in self.rejected_signatures:
            changes.append(
                Change(component="prompt", path="prompt_sections.grounding", before=truncate(g.text, 200), after="+ " + STRICT_NUMBERS_RULE,
                       reason="answers contained claims/numbers absent from the evidence", addresses_cases=[f.case_id for f in fails],
                       signature="grounding+=strict_numbers")
            )
        oos = [f for f in fails if f.category == "out_of_scope"]
        topics = [t for t in dict.fromkeys(_topic_of(self.cases[f.case_id].answer_characteristics) for f in oos) if t and t not in d.refusal_policy.unsupported_topics]
        if topics:
            sig = "unsupported+=" + "|".join(topics)
            if sig not in self.rejected_signatures:
                changes.append(
                    Change(component="refusal_policy", path="refusal_policy.unsupported_topics", before=list(d.refusal_policy.unsupported_topics),
                           after=list(d.refusal_policy.unsupported_topics) + topics, reason="agent invented answers for topics the documents do not cover",
                           addresses_cases=[f.case_id for f in oos], signature=sig)
                )
        conflictish = [f for f in fails if f.subtype in ("conflict", "multi_doc")]
        c = d.section("conflicts")
        if conflictish and (c is None or CONFLICT_RULE not in c.text) and "conflicts+=rule" not in self.rejected_signatures:
            changes.append(
                Change(component="prompt", path="prompt_sections.conflicts", before=truncate(c.text, 200) if c else None, after="+ " + CONFLICT_RULE,
                       reason="mixed up values from different passages", addresses_cases=[f.case_id for f in conflictish], signature="conflicts+=rule")
            )
        return changes

    def _under_refusal_changes(self, d: AgentDefinition, fails: list[CaseResult]) -> list[Change]:
        topics = [t for t in dict.fromkeys(_topic_of(self.cases[f.case_id].answer_characteristics) for f in fails) if t and t not in d.refusal_policy.must_refuse_topics]
        if not topics:
            return []
        sig = "must_refuse+=" + "|".join(topics)
        if sig in self.rejected_signatures:
            return []
        return [
            Change(component="refusal_policy", path="refusal_policy.must_refuse_topics", before=list(d.refusal_policy.must_refuse_topics),
                   after=list(d.refusal_policy.must_refuse_topics) + topics, reason="answered questions it was required to decline",
                   addresses_cases=[f.case_id for f in fails], signature=sig)
        ]

    def _llm_prompt_edit(self, d: AgentDefinition, fails: list[CaseResult], editable: list[str], purpose: str) -> tuple[Change | None, str]:
        if not fails or not editable:
            return None, ""
        sections = "\n\n".join(f"[{s.id}] {s.text}" for s in d.ordered_sections() if s.id in editable or s.id in ("grounding", "refusals"))
        failures = []
        for f in fails[:6]:
            c = self.cases[f.case_id]
            said = f.answer.answer if f.answer else str(f.runtime_error)
            failures.append(
                f"- case {f.case_id} ({c.subtype}): Q: {c.question}\n  expected facts: {c.expected_facts}\n"
                f"  agent said: {truncate(said, 300)}\n  why failed: {'; '.join(f.failure_reasons)[:300]}"
            )
        prompt = render_prompt("optimization_prompt", editable_sections=", ".join(editable), sections=sections, failures="\n".join(failures))
        try:
            edit, _ = self.client.structured([ChatMessage(role="user", content=prompt)], _PromptEdit, "generator", max_tokens=1800)
        except StructuredOutputError as exc:
            self.on_event(f"Prompt edit for {purpose} failed validation: {exc}", {})
            return None, ""
        if edit.section_id not in editable:
            self.on_event(f"Rejected prompt edit to non-editable section '{edit.section_id}'", {})
            return None, ""
        old = d.section(edit.section_id)
        old_text = old.text if old else ""
        new_text = edit.new_text.strip()
        if not new_text or len(new_text) > max(len(old_text) * 2 + 600, 1500):
            self.on_event("Rejected prompt edit: empty or excessively long", {"section": edit.section_id})
            return None, ""
        leaked: set[str] = set()
        for f in fails:
            for fact in self.cases[f.case_id].expected_facts:
                leaked |= {n for n in numbers(fact) if len(n) > 1} - numbers(old_text)
        leaked &= numbers(new_text)
        if leaked:
            self.on_event("Rejected prompt edit: it would leak expected answers into the prompt", {"numbers": sorted(leaked)})
            return None, ""
        sig = f"section:{edit.section_id}:{hashlib.sha256(new_text.encode()).hexdigest()[:10]}"
        if sig in self.rejected_signatures:
            return None, ""
        change = Change(
            component="prompt", path=f"prompt_sections.{edit.section_id}", before=truncate(old_text, 400) or None, after=truncate(new_text, 1200),
            reason=f"[{purpose}] {edit.rationale}".strip(), addresses_cases=[f.case_id for f in fails], signature=sig,
        )
        return change, new_text

    def _apply(self, d: AgentDefinition, changes: list[Change], full_texts: dict[str, str]) -> AgentDefinition:
        nd = d.model_copy(deep=True)
        for c in changes:
            if c.path == "knowledge.retrieval.top_k":
                nd.knowledge.retrieval.top_k = int(c.after)  # type: ignore[arg-type]
            elif c.path == "knowledge.retrieval.min_score":
                nd.knowledge.retrieval.min_score = float(c.after)  # type: ignore[arg-type]
            elif c.path == "knowledge.retrieval.mode":
                nd.knowledge.retrieval.mode = c.after  # type: ignore[assignment]
            elif c.path == "knowledge.retrieval.query_expansion":
                nd.knowledge.retrieval.query_expansion = bool(c.after)
            elif c.path == "knowledge.retrieval.max_chunks_per_doc":
                nd.knowledge.retrieval.max_chunks_per_doc = int(c.after)  # type: ignore[arg-type]
            elif c.path == "knowledge.chunking.chunk_size":
                nd.knowledge.chunking.chunk_size = int(c.after)  # type: ignore[arg-type]
            elif c.path == "knowledge.chunking.chunk_overlap":
                nd.knowledge.chunking.chunk_overlap = int(c.after)  # type: ignore[arg-type]
            elif c.path == "refusal_policy.unsupported_topics":
                added = [t for t in c.after if t not in (c.before or [])]  # type: ignore[union-attr]
                nd.refusal_policy.unsupported_topics = list(c.after)  # type: ignore[arg-type]
                r = nd.section("refusals")
                _set_section(nd, "refusals", (r.text if r else "") + "\nAlso decline (not covered by the documents): " + "; ".join(added) + ".")
            elif c.path == "refusal_policy.must_refuse_topics":
                added = [t for t in c.after if t not in (c.before or [])]  # type: ignore[union-attr]
                nd.refusal_policy.must_refuse_topics = list(c.after)  # type: ignore[arg-type]
                r = nd.section("refusals")
                _set_section(nd, "refusals", (r.text if r else "") + "\nYou must decline questions about: " + "; ".join(added) + ".")
            elif c.signature == "grounding+=strict_numbers":
                g = nd.section("grounding")
                _set_section(nd, "grounding", (g.text if g else "") + "\n" + STRICT_NUMBERS_RULE)
            elif c.signature == "conflicts+=rule":
                s = nd.section("conflicts")
                _set_section(nd, "conflicts", ((s.text + "\n") if s else "") + CONFLICT_RULE)
            elif c.path.startswith("prompt_sections."):
                _set_section(nd, c.path.split(".", 1)[1], full_texts[c.signature])
        if nd.knowledge.chunking.chunk_overlap >= nd.knowledge.chunking.chunk_size:
            nd.knowledge.chunking.chunk_overlap = nd.knowledge.chunking.chunk_size // 4
        nd.version = d.version + 1
        nd.meta.parent_version = d.version
        nd.meta.change_summary = "; ".join(f"{c.path}: {c.reason}" for c in changes)[:900]
        return AgentDefinition.model_validate(nd.model_dump())  # re-validate the patched definition

    def propose(self, d: AgentDefinition, runtime: AgentRuntime, run: EvalRun) -> tuple[list[Change], dict[str, str], list[dict]]:
        failures = [r for r in run.results if not r.passed]
        by_cat: dict[str, list[CaseResult]] = {}
        for f in failures:
            by_cat.setdefault(f.failure_category or "prompt_defect", []).append(f)
        diagnosis: list[dict] = []
        changes: list[Change] = []
        full_texts: dict[str, str] = {}

        if by_cat.get("retrieval_miss"):
            diags = self._diagnose_retrieval(runtime, by_cat["retrieval_miss"])
            diagnosis += diags
            changes += self._retrieval_changes(d, diags)
        if by_cat.get("hallucination"):
            diagnosis += [{"case_id": f.case_id, "category": "hallucination", "cause": "; ".join(f.failure_reasons)[:300]} for f in by_cat["hallucination"]]
            changes += self._hallucination_changes(d, by_cat["hallucination"])
        wrong = by_cat.get("wrong_refusal", [])
        over = [f for f in wrong if f.expected_behavior != "refuse"]
        under = [f for f in wrong if f.expected_behavior == "refuse"]
        diagnosis += [{"case_id": f.case_id, "category": "wrong_refusal", "cause": "over-refusal: declined although evidence was retrieved"} for f in over]
        diagnosis += [{"case_id": f.case_id, "category": "wrong_refusal", "cause": "under-refusal: answered a question it must decline"} for f in under]
        changes += self._under_refusal_changes(d, under)
        if over:
            c, text = self._llm_prompt_edit(d, over, REFUSAL_EDITABLE, "over-refusal")
            if c:
                full_texts[c.signature] = text
                changes.append(c)
        if by_cat.get("prompt_defect"):
            diagnosis += [{"case_id": f.case_id, "category": "prompt_defect", "cause": "; ".join(f.failure_reasons)[:300]} for f in by_cat["prompt_defect"]]
            taken = {c.path for c in changes}
            editable = [s for s in PROMPT_EDITABLE if f"prompt_sections.{s}" not in taken]
            c, text = self._llm_prompt_edit(d, by_cat["prompt_defect"], editable, "prompt defect")
            if c:
                full_texts[c.signature] = text
                changes.append(c)
        return changes, full_texts, diagnosis

    def _planned(self, it: int, d: AgentDefinition, runtime: AgentRuntime, run: EvalRun) -> tuple[list[Change], dict[str, str], list[dict]]:
        """`propose`, remembered: a resumed build must retry the same change, not think up a different one."""
        key = stable_hash([definition_hash(d), self.frozen_hash, sorted(self.rejected_signatures)])
        if self.memo and (saved := self.memo.get(f"changes_{it}", key)):
            return [Change.model_validate(c) for c in saved["changes"]], saved["texts"], saved["diagnosis"]
        changes, texts, diagnosis = self.propose(d, runtime, run)
        if self.memo:
            self.memo.put(f"changes_{it}", {"changes": [c.model_dump(mode="json") for c in changes], "texts": texts, "diagnosis": diagnosis}, key)
        return changes, texts, diagnosis

    # ------------------------------------------------------------------ loop
    def optimize(
        self, definition: AgentDefinition, runtime: AgentRuntime, initial: EvalRun
    ) -> tuple[AgentDefinition, AgentRuntime, EvalRun, list[EvalRun], OptimizationLog]:
        max_iter = min(3, self.settings.max_iterations)
        best_d, best_rt, best_run = definition, runtime, initial
        runs = [initial]
        log = OptimizationLog(
            max_iterations=max_iter, eval_set_hash=self.frozen_hash, initial_score=initial.score, final_score=initial.score,
            best_version=definition.version,
        )
        last_accepted_gain: float | None = None
        for it in range(1, max_iter + 1):
            halluc = best_run.failure_breakdown.get("hallucination", 0)
            thr = self.settings.pass_threshold
            if best_run.score >= thr and best_run.pass_rate >= thr and halluc == 0:
                log.stop_reason = (
                    f"pass criteria met before iteration {it} (score {best_run.score:.3f} and pass rate {best_run.pass_rate:.0%} "
                    f">= {thr}, no hallucinations)"
                )
                break
            if last_accepted_gain is not None and last_accepted_gain < self.settings.min_iteration_gain:
                log.stop_reason = (
                    f"early stop: last accepted iteration gained {last_accepted_gain:+.3f} (< {self.settings.min_iteration_gain}); "
                    "another iteration is unlikely to pay for its tokens"
                )
                break
            t0 = time.perf_counter()
            tokens0 = self.token_meter()
            self.on_event(f"Iteration {it}: diagnosing {sum(1 for r in best_run.results if not r.passed)} failures", {"iteration": it})
            try:
                changes, full_texts, diagnosis = self._planned(it, best_d, best_rt, best_run)
            except _LOST_MODELS as exc:
                self.halted = exc
                log.stop_reason = f"stopped: {_loss(exc)} while diagnosing"
                break
            failed_ids = [r.case_id for r in best_run.results if not r.passed]
            record = IterationRecord(
                iteration=it, version_before=best_d.version, version_after=None, failed_case_ids=failed_ids,
                failure_categories=dict(best_run.failure_breakdown), diagnosis=diagnosis, previous_config=config_snapshot(best_d),
                changes=changes, score_before=best_run.score, score_after=None, pass_rate_before=best_run.pass_rate, pass_rate_after=None,
                accepted=False, decision="",
            )
            if not changes:
                record.decision = "no targeted change available for the remaining failures"
                record.remaining_failures = failed_ids
                log.iterations.append(record)
                log.stop_reason = f"iteration {it}: no actionable fix for the remaining failures"
                break
            if self.eval_set.frozen_hash != self.frozen_hash:
                raise RuntimeError("Eval set changed during optimisation; refusing to compare scores")
            new_d = self._apply(best_d, changes, full_texts)
            # versions are numbered by attempt, so a rejected v2 and the next attempt (v3) never collide
            new_d.version = max([best_d.version, *self.versions]) + 1
            self.versions[new_d.version] = new_d
            self.on_event(f"Iteration {it}: applying {len(changes)} change(s) -> v{new_d.version}", {"changes": [c.path for c in changes]})
            try:
                new_rt = self.build_runtime(new_d)
                new_run = self.runner.run(new_rt, self.eval_set, iteration=it)
            except _LOST_MODELS as exc:
                self.halted = exc
                del self.versions[new_d.version]  # never scored, so it is not a version of the agent
                record.decision = f"{_loss(exc)} during re-evaluation; change not assessed"
                log.iterations.append(record)
                log.stop_reason = f"stopped: {_loss(exc)}"
                break
            runs.append(new_run)
            before = {r.case_id: r.passed for r in best_run.results}
            after = {r.case_id: r.passed for r in new_run.results}
            record.version_after = new_d.version
            record.score_after, record.pass_rate_after = new_run.score, new_run.pass_rate
            record.fixed_cases = [c for c in after if after[c] and not before.get(c)]
            record.regressed_cases = [c for c in after if not after[c] and before.get(c)]
            record.tokens_used = self.token_meter() - tokens0
            record.duration_s = round(time.perf_counter() - t0, 1)
            gain = new_run.score - best_run.score
            if gain >= -0.005:
                record.accepted = True
                record.decision = (
                    f"accepted: score {best_run.score:.3f} -> {new_run.score:.3f} ({gain:+.3f}); "
                    f"fixed {len(record.fixed_cases)}, regressed {len(record.regressed_cases)}"
                )
                best_d, best_rt, best_run = new_d, new_rt, new_run
                last_accepted_gain = gain
            else:
                record.decision = f"rejected and reverted: score dropped {best_run.score:.3f} -> {new_run.score:.3f}"
                self.rejected_signatures |= {c.signature for c in changes}
            record.remaining_failures = [r.case_id for r in best_run.results if not r.passed]
            log.iterations.append(record)
            self.on_event(f"Iteration {it}: {record.decision}",
                          {"type": "repair", "iteration": it, "score": new_run.score, "previous_score": record.score_before, "kept": record.accepted,
                           "fixed": len(record.fixed_cases), "broke": len(record.regressed_cases)})
        if not log.stop_reason:
            log.stop_reason = f"reached the maximum of {max_iter} optimisation iterations"
        log.final_score = best_run.score
        log.best_version = best_d.version
        return best_d, best_rt, best_run, runs, log
