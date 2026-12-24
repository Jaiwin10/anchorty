# Stage 1: Engine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the build engine fast to a first draft, interruptible, consistent in scoring, and able to act on the user's ruling when files disagree.

**Architecture:** Keep the linear `Factory._build`, and put a small checkpoint store under it so a stopped build replays finished work. Evaluation becomes concurrent with a per-answer ledger. User rulings live in their own definition field, which no optimiser step can edit.

**Tech Stack:** Python 3.11+, pydantic, SQLite, openpyxl, python-pptx, pytest.

**Spec:** docs/superpowers/specs/2026-12-24-hosted-agent-builder-design.md (sections "Build" and "Engine changes")

## Global Constraints
- A scored pass uses one model per role; never swap mid-pass.
- Unanswered conflicts never block a build; the agent cites both sides.
- Both sides of any conflict need verbatim quotes.
- Existing tests keep passing. New behaviour runs offline with `tests/simulator.py`.
- Old agent definitions and demo bundles still load.

## Review Focus
1. Quota runs out in the middle of a test pass: unanswered questions must not be scored as failures (Task 3).
2. The user's ruling contradicts test questions already written from the losing passage: those tests are dropped (Task 6).
3. A workbook with several sheets, blank rows or a title-only sheet: rows are kept with their sheet name (Task 1).
4. A small file that unpacks to gigabytes: refused with a readable error (Task 1).
5. The optimiser rewrites the conflicts section after the user has ruled: the ruling survives (Task 6).

### Task 1: XLSX and PPTX
**Files:** modify `document_processing/loaders.py`, `chunker.py`, `profile.py`, `schemas/agent.py`, `generator/*`, `runtime/agent_runtime.py`; test `tests/unit/test_office_formats.py`
**Produces:** `LoadedDocument.tabular: bool` (true for csv and xlsx); `MAX_UNPACKED_BYTES = 200 MB`
- [ ] Tests: two-sheet workbook gives rows with a `Sheet` column; slides become pages, including tables and notes; archive over the limit gives status `error`; xlsx agent can use `csv_lookup`
- [ ] Implement, run, commit

### Task 2: One model per role
**Files:** modify `llm/context.py`, `llm/client.py`, `llm/base.py`, `llm/groq.py`; test `tests/unit/test_model_pinning.py`
**Produces:** `RunContext.pin_roles: set[str]`, `RunContext.pins: dict[str, tuple[str, str]]`; `LLMRequestError(LLMError)` for a request the provider refuses
- [ ] Tests: first route to answer is pinned; when it later fails the client raises instead of falling back; unpinned roles still fall back
- [ ] Implement, run, commit

### Task 3: Concurrent tests with a ledger
**Files:** create `utils/parallel.py`, `pipeline/checkpoint.py`; modify `evaluation/runner.py`, `judging/judge.py`, `runtime/agent_runtime.py`, `tools/registry.py`, `config/settings.py`; test `tests/unit/test_parallel_eval.py`
**Produces:** `parallel_map(fn, items, workers, on_done=None) -> list` (keeps order and run context, stops on first error); `Checkpoints(root).get(key, fingerprint)`, `.put(key, fingerprint, value)`; `CaseLedger.get/put`; `EvalRunner(judge, workers=1, ledger=None)`; setting `eval_concurrency = 4`
- [ ] Tests: results stay in question order; questions overlap in time; tool limits are per answer; losing the model mid-pass raises and keeps finished answers; the rerun asks only the missing ones
- [ ] Implement, run, commit

### Task 4: Draft first, pause and resume
**Files:** modify `pipeline/factory.py`, `persistence/store.py`, `cli.py`; test `tests/end_to_end/test_resume.py`
**Produces:** `Factory.resume(agent_id, extra_tokens=0) -> FactoryResult`; `Factory.chat_runtime(agent_id) -> tuple[AgentRuntime, bool]` (second value: tested); artifacts `draft_definition.json`, `build_request.json`; `Store.reopen_run(run_id)`
- [ ] Tests: draft is chat-ready before any conflict analysis call; a build stopped at each of graph, test writing, mid-pass and optimisation finishes on resume without repeating finished calls and with the same test set; resuming a finished build is a no-op
- [ ] Implement, run, commit

### Task 5: Full coverage and wording conflicts
**Files:** modify `undertow/graph.py`, both undertow prompts, `tests/simulator.py`; test `tests/unit/test_conflict_detection.py`
**Produces:** `Conflict.kind: "value" | "rule"`; `Conflict.key: str` (stable across rebuilds); `stats["passages_analysed"]`, `stats["passages_total"]`; `modality(text) -> "required"|"optional"|"allowed"|"forbidden"|None`
- [ ] Tests: more than 36 passages are all read; "must" vs "optional" and "allowed" vs "not allowed" are candidates; "must" vs "must" isn't; overlapping chunks don't report one conflict twice; a token limit stops reading and the share is reported
- [ ] Implement, run, commit

### Task 6: Conflict rulings
**Files:** create `undertow/rulings.py`; modify `schemas/agent.py`, `undertow/hardening.py`, `undertow/redteam.py`, `pipeline/factory.py`; test `tests/unit/test_rulings.py`, `tests/end_to_end/test_rulings.py`
**Produces:** `Ruling(conflict_key, choice: "source"|"both"|"skip", claim_id)`; `Factory.conflicts(agent_id) -> list[dict]`; `Factory.rule(agent_id, conflict_key, choice, claim_id="")`; `AgentDefinition.owner_rulings: list[str]`, rendered last
- [ ] Tests: ruling reaches the system prompt; losing-side tests are dropped and the conflict test expects only the chosen value; red-team treats the losing value as wrong; ruling after a finished build then `resume` retests; optimiser edits leave rulings intact
- [ ] Implement, run, commit

### Task 7: Command line and docs
**Files:** modify `cli.py`, `README.md`, `docs/ARCHITECTURE.md`, `docs/UNDERTOW.md`
- [ ] `anchorty resume AGENT [--extra-tokens N]`, `anchorty conflicts AGENT [--rule KEY --use CLAIM|both|skip]`; docs match behaviour; full suite and ruff pass; commit
