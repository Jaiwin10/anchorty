# ANCHORTY architecture

This document explains how information travels through the factory, which component owns each decision, and why the
design looks the way it does. The guiding principle: **the LLM proposes, deterministic code verifies.** Wherever a small
open model could quietly mislead the pipeline, there is a check that does not involve an LLM.

## 1. Data flow

```
brief + files
   │
   ├─ document_processing.loaders ──► LoadedDocument (status ok|empty|error|unsupported, pages/rows, sha256)
   │        failures are reported, never dropped (documents_manifest.json)
   ├─ retrieval.KnowledgeIndex ──► chunks.jsonl + embeddings.npy + ChromaDB collection (per chunking/embedding fingerprint)
   │
   ├─ intake.IntakeInterviewer.analyze ──► intake_analysis.json (≤5 questions, each with a default assumption)
   ├─ intake.build_requirements ──► requirements.json (answers or recorded assumptions; real filenames; registered tools only)
   ├─ grounding.GroundabilityGuard ──► grounding_report.json (verified quotes; downgrades; refusal boundaries)
   │        ▲ human checkpoint (UI): edit topics, re-check, approve → requirements.approved_by_human
   │
   ├─ generator.AgentGenerator ──► draft_definition.json (can be chatted with from here on, marked untested)
   │        tool_selection.select_tools: LLM proposal × requester-signal evidence gate × structural preconditions
   ├─ undertow.build_graph ──► undertow/knowledge_graph.json (claims, entities, contradictions, distractors)
   ├─ evaluation.EvalSetGenerator ──► verified cases + rejection log
   ├─ undertow.rulings ──► the owner's decisions on conflicts, if any (rulings.json)
   ├─ undertow.apply_preflight ──► hardened v1 (rulings, conflict disclosure, look-alike rule, hybrid retrieval)
   ├─ undertow.align_tests ──► eval_set.json (tests in line with the rulings; frozen hash)
   ├─ generator.tournament (optional) ──► tournament.json (winner by subset score)
   ├─ undertow.Predictor ──► undertow/predictions.json (sealed: hashed before any agent call)
   ├─ judging.run_calibration ──► judge_calibration.json
   ├─ evaluation.EvalRunner(runtime, judge) ──► eval_results/iteration_0.json
   ├─ (optional) ablation without hardening ──► undertow/ablation.json
   ├─ optimization.Optimizer (≤3) ──► iteration_log.json + definitions/agent_definition.vN.json + eval_results/iteration_N.json
   ├─ undertow.run_redteam ──► undertow/redteam.json
   ├─ undertow.evaluate_predictions ──► undertow/prediction_scoring.json (+ observations.jsonl for learning)
   └─ reporting ──► scorecard.json + quality_report.md + agent_definition.json (best version)
```

Every artifact is written as soon as it exists, so a run that fails late still leaves its evidence on disk. The SQLite
audit log (`events`) records each stage, warning and decision against the run id.

## 2. Components and contracts

| Package | Owns | Contract (Pydantic) |
|---|---|---|
| `config` | settings resolution (defaults → env/.env/Streamlit secrets → UI overrides) | `Settings` (secrets env-only) |
| `llm` | provider adapters, role routing, fallback, rate limiting, cache, budget, telemetry, JSON validation with feedback retries | `ChatMessage`, `LLMResponse` |
| `document_processing` | loading, profiling, chunking | `LoadedDocument`, `Chunk` |
| `retrieval` | embeddings, vector store abstraction, BM25, hybrid RRF retrieval, rank diagnostics | `RetrievalResult` |
| `intake`, `grounding` | requirements and coverage | `IntakeAnalysis`, `Requirements`, `GroundingReport` |
| `generator` | declarative agent definitions, tool gate, tournament | `AgentDefinition` (extra fields forbidden, code patterns rejected) |
| `tools` | registry, implementations, permission enforcement | tool `Input`/`Output` models |
| `runtime` | executing a definition: retrieval → bounded tool loop → output contract → citation verification | `AgentAnswer`, `TurnResult` |
| `evaluation`, `judging` | test generation/verification and scoring | `EvalSet`, `CaseResult`, `EvalRun` |
| `optimization` | diagnosis, targeted patches, acceptance, logging | `IterationRecord`, `OptimizationLog` |
| `undertow` | graph, prediction, red-team, hardening | `KnowledgeGraph`, `Prediction`, `RedTeamReport` |
| `pipeline` | orchestration, workspaces, regression, baseline, bundles | `FactoryResult` |
| `persistence` | agents, versions, runs, events, LLM calls, cache, KB versions | SQLite schema in `store.py` |

## 3. Key design decisions

**Declarative definitions, assembled by code.** The generator's LLM writes prose sections and suggests parameters. The
factory then clamps parameters to safe ranges, attaches real document hashes, enforces the output contract, and appends
any hard grounding or refusal rule the draft omitted. The runtime never executes anything from a definition: tools are
referenced by registry id and run by the runtime under the binding's permissions.

**Structured prompt sections.** The system prompt is stored as named sections (`identity`, `scope`, `grounding`,
`citations`, `refusals`, `conflicts`, `tools`, `format`, `learned_rules`). This is what makes optimisation *targeted*: a
prompt-defect fix edits one section, refusal fixes touch only scope and refusals, and grounding can be strengthened but never removed.

**Verification everywhere an LLM could mislead.**
- groundability: verdict quotes must appear in the cited chunk;
- eval generation: facts must be supported by the source text (exact numbers), quotes must be verbatim, and false premises absent;
- judge: fact credit requires a quote that appears in the answer; disagreements trigger order reversal;
- judge: sees the same passages as the agent, in full, plus the owner's rulings on conflict questions;
- runtime: citations to chunks that were not retrieved, or quotes not in the cited chunk, are removed and logged;
- Undertow: claims without a verified quote are dropped;
- optimiser: prompt edits that introduce numbers from failing cases' expected answers are rejected (answer leakage).

**Frozen tests.** The eval set's content hash is recorded in the iteration log and the scorecard, and checked before every
re-run. The optimiser cannot raise its score by changing the questions.

**Re-chunking-safe scoring.** Optimisation may change chunking, so "expected source retrieved" is decided by content
(a retrieved chunk from the expected document that contains the supporting quote or most expected facts), not by chunk id.

**Rate-limit-aware economy.** Deterministic checks run first, so the LLM judge is called only on inconclusive cases.
Generation batches several passages per call, identical calls are served from the SQLite cache, and the token budget is
enforced per run; the report states when a stage was skipped because of it.

**Failure is visible.** Unreadable documents, invalid model output, unverifiable cases, budget exhaustion, provider
fallback and interrupted runs are all recorded as events and surfaced in the UI and reports.

**One model per role while scoring.** From the first test on, the agent and judge roles are pinned to the model that
answered first (`RunContext.pins`). If it goes away the build stops instead of finishing the pass on another model, and an
outage is never counted as a failed question. If a pinned model is no longer configured when the build resumes, graded
answers are discarded and every question is asked again.

**Builds can stop anywhere and continue.** Each finished stage is saved in `checkpoints/` with a fingerprint of its inputs,
and each graded answer is appended to `checkpoints/answers.jsonl`, keyed by the exact definition and question.
`Factory.resume` replays what is there and runs what is missing: same test set, same sealed predictions, same planned repair.
Changed inputs, such as a new ruling, invalidate only the stages that depend on them.

**Running out of models is a controlled stop.** `BudgetExceededError`, `LLMUnavailableError` (every provider in a
role's route failed, e.g. a daily quota with the fallback down) and `LLMRequestError` are the halting errors (`pipeline/halt.py`). Once
iteration 0 is scored, a halting stage is skipped and recorded in `scorecard.skipped_stages`. Before that, the run writes
`run_halt.json` and an explicit *Not built* report, and returns a score-less `FactoryResult` instead of raising.

## 4. Runtime protocol

The runtime appends `prompts/runtime_protocol.txt` to the definition's system prompt. Each model step returns JSON:
either `{"type": "tool_call", "tool": ..., "arguments": ...}` or a final answer matching `AgentAnswer`
(`answer, citations[], refused, refusal_reason, confidence`). A turn allows at most three tool rounds, and tool results
are fed back as `TOOL_RESULT` messages. When retrieval returns nothing and no tools are attached, the runtime refuses
without calling the model (`refuse_when_no_evidence`).

## 5. Persistence and versions

`data/anchorty.db` (SQLite, WAL) holds:
- the agent library, definition versions with scores, and knowledge-base versions
- runs and the audit event log
- every LLM call (role, provider, model, tokens, latency, cached, fallback, errors)
- the response cache

Large artifacts live under `data/agents/<agent_id>/{documents,artifacts,index,checkpoints}`. On start-up, runs left `running` by a
previous process are marked `interrupted`, never hidden. Bundles (`documents/` + `artifacts/`) can be exported as zip
files and imported into another installation; the hosted app seeds its library from `demos/`.

## 6. Example configuration

```dotenv
ANCHORTY_LLM_PROVIDER=groq
ANCHORTY_FALLBACK_PROVIDER=ollama
ANCHORTY_GENERATOR_MODEL=openai/gpt-oss-20b
ANCHORTY_AGENT_MODEL=openai/gpt-oss-20b
ANCHORTY_JUDGE_MODEL=qwen/qwen3.8-27b
ANCHORTY_RUN_TOKEN_BUDGET=400000
```

For a complete generated definition, see any `demos/*/artifacts/agent_definition.json`. An abridged example:

```json
{
  "schema_version": "1.0",
  "agent_id": "i-need-an-ai-assistant-tha-1a2b3c",
  "name": "Shore HR Policy Assistant",
  "version": 2,
  "prompt_sections": [{"id": "identity", "title": "Identity", "text": "You are ..."}, "..."],
  "knowledge": {
    "sources": [{"filename": "leave_policy.pdf", "kind": "pdf", "sha256": "..."}],
    "chunking": {"chunk_size": 800, "chunk_overlap": 120, "csv_rows_per_chunk": 1},
    "embedding": {"embedder": "onnx-minilm", "model_name": "all-MiniLM-L6-v2", "backend": "chroma"},
    "retrieval": {"top_k": 6, "mode": "hybrid", "min_score": 0.15, "max_chunks_per_doc": 4, "query_expansion": false}
  },
  "tools": [],
  "output_contract": {"format": "json", "max_answer_words": 220, "citations_required": true, "min_citations": 1},
  "refusal_policy": {"must_refuse_topics": ["legal advice"], "unsupported_topics": ["medical insurance claims"], "refuse_when_no_evidence": true},
  "meta": {"factory_version": "1.0.0", "parent_version": 1, "change_summary": "knowledge.retrieval.top_k: ..."}
}
```
