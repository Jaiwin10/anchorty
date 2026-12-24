<p align="center"><img src="docs/brand/anchorty-mark.svg" width="72" alt="Anchorty anchor mark"></p>

<h1 align="center">ANCHORTY</h1>
<p align="center"><em>Agents anchored in evidence.</em></p>

**Anchorty is an autonomous AI agent engineering platform that transforms natural-language requirements and knowledge documents into tested, optimized, deployable AI agents.**

Give it a one-paragraph brief and a folder of documents. Anchorty interviews the requester, checks what the documents can
actually support, generates a declarative agent (system prompt, retrieval configuration, tools, output contract),
writes its own evaluation set from the documents, judges the agent like a QA engineer, diagnoses every failure, applies
targeted fixes for up to three iterations — and hands back a working agent with an honest quality report.

Its signature subsystem, **Undertow**, predicts *which* tests an agent will fail before the agent answers any of them,
attacks the agent where the knowledge base is treacherous, and then scores its own predictions against what really happened.

---

## Host it
Anchorty also runs as a web service with accounts, private agents, public links and an API: see [docs/HOSTING.md](docs/HOSTING.md)
and [docs/API.md](docs/API.md). `anchorty serve` starts it locally.

## Contents
- [What it does](#what-it-does) · [Architecture](#architecture) · [Undertow](#undertow-predictive-failure-intelligence)
- [Quick start](#quick-start) · [Configuration](#configuration) · [Using the platform](#using-the-platform)
- [How evaluation works](#how-evaluation-works) · [How optimisation works](#how-optimisation-works) · [When the models run out](#when-the-models-run-out)
- [Demonstrations](#demonstrations) · [Testing](#testing) · [Deployment](#deployment) · [Known limitations](#known-limitations)

## What it does

| | Where it lives | What makes it trustworthy |
|---|---|---|
| Interview | `src/anchorty/intake/` | ≤5 questions; every unanswered question becomes a recorded assumption |
| Groundability check | `src/anchorty/grounding/` | verdicts must quote the documents verbatim; gaps become refusal boundaries |
| Draft agent | `src/anchorty/generator/` | ready to chat with before testing; a validated declarative definition with no executable content |
| Conflict check | `src/anchorty/undertow/` | finds different numbers and opposite rules, quotes both sides, and lets you rule which is right |
| Test writing | `src/anchorty/evaluation/generator.py` | every test is verified against its source passage; rejected ones are logged |
| Judging | `src/anchorty/judging/` | deterministic checks first; a judge from another model family where needed; order-reversal re-check |
| Repair | `src/anchorty/optimization/` | targeted fixes, a frozen test set, revert on regression, answer-leak guard, at most 3 rounds |
| Honest report | `src/anchorty/reporting/` | opens with *what still fails and why*; readiness gate; costs |
| Runtime | `src/anchorty/runtime/` | verifies citations against retrieved evidence; enforces the tool allow-list |

It also has a human checkpoint for requirements, a token budget, builds that can stop and resume, retesting after documents
change, a prompt tournament and a comparison against a hand-written agent.

## Architecture

```mermaid
flowchart LR
  B[Brief] --> I[Intake interviewer<br/>≤5 questions]
  D[(Documents<br/>PDF · DOCX · PPTX · TXT · CSV · XLSX<br/>web pages · scans · photos)] --> P[Ingest & chunk] --> X[(Knowledge index<br/>ChromaDB + BM25)]
  I --> R[Requirements] --> H{{Human checkpoint}}
  X --> G[Groundability guard<br/>verified quotes]
  R --> G --> H
  H --> A[Agent generator<br/>+ tool evidence gate]
  A -. chat with the draft .-> RUN
  A --> U1[Undertow graph<br/>claims · conflicts · look-alikes]
  U1 --> E[Eval generator<br/>verified]
  U1 -. conflicts .-> O1{{Owner's rulings<br/>optional}}
  E --> U2[Hardening, tests frozen]
  O1 --> U2
  U2 --> T[Prompt tournament]
  T --> U3[Undertow predictions<br/>sealed before testing]
  U3 --> J[Run agent + judge]
  J --> O[Critic–optimizer ≤3]
  O --> J
  O --> RT[Undertow red-team]
  RT --> Q[Scorecard + quality report<br/>+ prediction scoring]
  Q --> RUN[Generic runtime<br/>chat UI · CLI]
```

**Roles, not models.** Every LLM call goes through a role (`generator`, `agent`, `judge`) that the router maps to a
provider and model. By default the judge uses a *different model family* from the agent, to reduce self-preference.
Providers: **Groq** (default), **Google Gemini** and **Ollama** (local fallback). Adding a provider is one class with
`chat()` and `health()` methods (`src/anchorty/llm/`).

**Rate limits are first-class.** A per-model sliding-window limiter (requests and tokens per minute) also reads Groq's
`x-ratelimit-*` headers, honours `retry-after` on 429, backs off exponentially on transport/5xx errors, and falls back to
Ollama when a quota can't be waited out. Responses are cached in SQLite; every call is recorded with tokens and latency.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the data flow, artifacts and design decisions.

```
ANCHORTY/
├── app.py                     Streamlit entry point
├── frontend/                  UI: pages, shared components, background job manager
├── src/anchorty/
│   ├── config/                settings (env + .env + UI overrides; secrets env-only)
│   ├── llm/                   providers (Groq, Ollama), router, rate limiter, cache, budgets
│   ├── document_processing/   loaders (PDF, DOCX, PPTX, TXT/MD, CSV, XLSX), chunker, profiles
│   ├── retrieval/             ONNX MiniLM embeddings, ChromaDB/NumPy stores, BM25, hybrid retriever
│   ├── intake/  grounding/  generator/  evaluation/  judging/  optimization/  reporting/
│   ├── runtime/               generic agent runtime
│   ├── tools/                 registry + csv_lookup, calculator, weather (Open-Meteo), current_date
│   ├── undertow/              knowledge graph, failure predictor, red-team, hardening
│   ├── pipeline/              factory orchestrator, regression/baseline, bundle import/export
│   └── persistence/           SQLite store (agents, versions, runs, audit events, LLM telemetry, cache)
├── prompts/                   every prompt template (committed, hashed into artifacts)
├── registry/tools_registry.json
├── demos/                     hr_assistant/, procurement_assistant/ (documents, prompts, full artifacts)
├── tests/                     unit, integration, end_to_end, ui
├── scripts/                   demo document builder, demo runner
├── deployment/                Streamlit Community Cloud guide and secrets template
└── docs/                      architecture and Undertow design notes
```

## Undertow: predictive failure intelligence

Most agent factories wait for tests to fail. Undertow asks *where will this agent be pulled under?* before it answers
anything, and then checks itself.

1. **Knowledge intelligence graph.** Atomic `(subject, attribute, value)` claims are extracted from every passage: by the LLM
   for prose, with *verified verbatim quotes*, and deterministically for CSV rows. Entities are linked across documents.
   Conflict candidates (same subject, with different numbers or opposite rules such as "must" and "optional") are found deterministically and adjudicated by
   the judge model as *contradiction*, *superseded* (the same rule at different dates or versions, i.e. version drift),
   or *different context*. The two kinds of mistake are not equally costly: a false conflict makes the agent cite both
   sources, a false "different context" hides a real one. So a *different context* verdict must quote, verbatim from
   each side's own passage, the scope its value applies to, or it is downgraded to *contradiction*. If those scopes are
   only dates or versions, it becomes *superseded*, and the agent is told which source is current. Near-duplicate
   passages with different numbers are flagged as retrieval **distractors**.
2. **Failure prediction.** For every eval case Undertow computes features from the graph and the agent's own retriever
   (rank of the supporting passage vs `top_k`, retrieval margin, exposure to contradictions and look-alikes, multi-document
   need, numeric load, lexical gap, trap type, out-of-scope proximity). It outputs a failure probability and a predicted
   failure category. **Predictions are hashed and written to disk before the agent answers a single question.**
3. **Self-scoring.** After the initial evaluation Undertow reports AUROC, precision@k, lift over the base failure rate,
   recall, Brier score and category accuracy, against a random baseline and an (optimistic, in-sample) subtype baseline.
   Observations accumulate across runs; with enough data the weights are re-fitted by regularised logistic regression,
   shrunk toward documented priors.
4. **Pre-flight hardening + ablation.** Confirmed contradictions are disclosed to the agent with their sources, and look-alike
   passages trigger exact-match instructions and hybrid retrieval. An optional ablation runs the frozen eval set with and
   without hardening to measure the effect.
5. **Red-team lab.** Attacks are built from graph findings: ask about a contradiction, assert a *mutated* real number (false
   premise), probe an unsupported topic, or ask about one of two look-alike passages. Each has a deterministic pass check.

Design notes and the concept selection are in [docs/UNDERTOW.md](docs/UNDERTOW.md).

## Quick start

Requirements: Python 3.11+, about 1 GB of disk for dependencies (no PyTorch), and either a Groq API key or Ollama.

```bash
git clone https://github.com/Jaiwin10/anchorty.git && cd anchorty
python3.12 -m venv .venv && source .venv/bin/activate      # or: uv venv --python 3.12
pip install -r requirements-dev.txt
cp .env.example .env                                         # then set GROQ_API_KEY=...
streamlit run app.py                                         # UI on http://localhost:8501
```

For a demonstration, start from a clean workspace that contains only the two committed demo agents (it is seeded from
`demos/` on first start and leaves your working library untouched):

```bash
ANCHORTY_DATA_DIR=data/showcase streamlit run app.py         # then open Guided walkthrough
```

The first embedding call downloads the all-MiniLM-L6-v2 ONNX model (~80 MB) into `~/.cache/chroma`.

**CLI**
```bash
anchorty health                                                      # providers, routes, storage
anchorty forge --brief-file demos/hr_assistant/brief.txt \
               --docs demos/hr_assistant/documents --unattended      # build, test, optimise
anchorty resume <agent-id> [--extra-tokens N]                        # continue a stopped or killed build
anchorty conflicts <agent-id>                                        # statements that disagree, with both quotes
anchorty conflicts <agent-id> --rule <key> --use <claim|both|skip>   # say which is right, then `resume` to retest
anchorty chat <agent-id | bundle-dir>                                # talk to any agent, or to its untested draft
anchorty regress <agent-id> --docs demos/hr_assistant/documents_v2   # regression mode
anchorty baseline <agent-id> --definition demos/hr_assistant/human_baseline/agent_definition.json
```
(`pip install -e .` provides the `anchorty` command; otherwise use `PYTHONPATH=src python -m anchorty.cli ...`.)

## Configuration

All settings come from environment variables or `.env` (see [.env.example](.env.example)). Non-secret settings can also be
changed on the Settings page, which persists them to `data/settings.json`. API keys are only read from the environment.

| Variable | Default | Purpose |
|---|---|---|
| `GROQ_API_KEY` | — | Groq credentials (never committed; Streamlit Cloud: Secrets panel) |
| `GEMINI_API_KEY` | — | Google Gemini credentials, used when `ANCHORTY_LLM_PROVIDER=gemini` |
| `ANCHORTY_LLM_PROVIDER` / `ANCHORTY_FALLBACK_PROVIDER` | `groq` / `ollama` | primary provider and fallback |
| `ANCHORTY_GENERATOR_MODEL` / `ANCHORTY_AGENT_MODEL` | `openai/gpt-oss-20b` / `openai/gpt-oss-120b` | drafting, eval writing and optimisation / the agent itself. Separate models draw on separate free-tier daily quotas |
| `ANCHORTY_JUDGE_MODEL` | `qwen/qwen3.8-27b` | judge — deliberately a different model family |
| `ANCHORTY_GROQ_RPM` / `ANCHORTY_GROQ_TPM` | `30` / `8000` | client-side throttle per model (also adapts to response headers) |
| `ANCHORTY_OLLAMA_MODEL` | `qwen3:8b` | local model |
| `ANCHORTY_VECTOR_BACKEND` | `chroma` | `chroma` (persistent) or `numpy` |
| `ANCHORTY_RUN_TOKEN_BUDGET` | `400000` | hard token budget per factory run (stops early and says so) |
| `ANCHORTY_MAX_ITERATIONS` | `3` | optimisation iterations (capped at 3) |
| `ANCHORTY_PASS_THRESHOLD` | `0.85` | score *and* pass rate required to stop early |
| `ANCHORTY_EVAL_CONCURRENCY` | `4` | test questions asked at the same time, within the provider's rate limits |
| `ANCHORTY_MIN_EVAL_CASES` | `24` | target size of the generated eval set (minimum 20) |
| `ANCHORTY_ENABLE_TOURNAMENT` / `ANCHORTY_ENABLE_REDTEAM` | `false` / `true` | the two most optional stages; the tournament is off by default because it is the most expensive one (see [demos/README.md](demos/README.md#where-the-tokens-go)) |

## Using the platform

The sidebar is grouped by what you are doing; quality pages share one **Working on** agent selector, so switching pages
keeps the same agent in view. Stored demonstration runs are labelled as such everywhere; nothing on a quality page calls a model.

**Workspace · Overview / Guided walkthrough** — what the platform does, every agent with its real score and readiness,
provider health and recent activity; the walkthrough follows one agent's recorded run in nine steps, each linking to the
page with the full evidence.

**Build · Create agent** — brief plus uploads (or a bundled demo folder) → document preview with extraction status → intake
questions → requirements and groundability report → **human checkpoint** (edit topics, re-check groundability, approve) →
background build with live stage tracking. *Run unattended* does all of this with default assumptions. Without a reachable model the build buttons are disabled with an explanation.

**Build · Agent library** — every agent with status, readiness and score; definition, tool decisions, version diff,
knowledge base, requirements and audit trail; bundle **export and import** (zip; unsafe archive paths are rejected);
delete with typed confirmation.

**Build · Agent runtime** — chat with any agent: example questions from its own test set, sources with verified quotes,
declined answers flagged, tool calls and an optional execution trace.

**Quality · Evaluations / Optimization / Undertow / Reports** — per-case evidence and judge verdicts with a clickable case
table; the score across iterations with each diagnosis and targeted change; Undertow's conflicts, knowledge map,
predicted-vs-actual chart and red-team results; the quality report with every artifact, plus regression mode and the
human-baseline comparison.

**Platform · Tool registry / Settings** — schemas, permissions and assignments of every tool, with a live sandbox; provider
health, model routing, retrieval/evaluation/budget settings, LLM usage and cache controls. Keys are never displayed.

## How evaluation works

1. Passages are sampled across documents, content-dense first. The generator writes questions **per passage** with
   expected facts and a verbatim supporting quote (`prompts/eval_generation_prompt.txt`), plus multi-document,
   false-premise, ambiguous, incomplete-context and out-of-scope cases (`eval_multidoc`, `eval_edge`, `eval_refusal`).
2. **Verification** before acceptance: the quote must occur in the passage; every expected fact must be supported by it,
   with exact numbers; false premises must *not* be supported; multi-doc cases need verified facts from both documents;
   out-of-scope questions must not be semantically close to documented content. Rejections are logged with reasons.
3. The set is **frozen** (content hash) and reused unchanged for every iteration.
4. **Judging** per case: refusal (from the output contract), citations checked against retrieved chunks, expected source
   retrieved and cited, per-fact coverage (deterministic), and numbers that appear in no evidence. The LLM judge (different family,
   blinded) is called only when the deterministic layer is inconclusive. It must quote the answer for every fact it
   credits, and those quotes are verified. Disagreement triggers an **order-reversal re-run**; unstable verdicts are discarded.
5. **Calibration probes** give the judge a gold answer, the same answer padded with fluent filler, and a version with one
   number changed. This measures verbosity bias and sensitivity on the run's own data.

Score per answerable case: `0.6 × fact coverage + 0.25 × grounded + 0.15 × valid citations`. A pass requires
score ≥ 0.7, coverage ≥ 0.5 and grounded. Refusal cases pass only if the agent declines.

## How optimisation works

Each failure carries a category from the judge:
- **retrieval miss** — the supporting passage was not retrieved
- **prompt defect** — evidence was retrieved but the answer was incomplete or malformed
- **hallucination** — unsupported or contradicted claims
- **wrong refusal** — declined an answerable question, or answered a forbidden one

The optimiser diagnoses each failure with evidence (for example, the rank and similarity of the passage that *should*
have been retrieved) and applies only the matching fix:
- retrieval misses: `top_k`, similarity threshold, hybrid retrieval, query expansion or chunking
- prompt defects: a single-section prompt edit, rejected if it would leak expected answers
- hallucinations: stricter grounding and explicit refusal boundaries
- wrong refusals: scope and refusal edits

The new version is re-evaluated on the same frozen set and **kept only if the score does not drop**. The loop stops at
the pass criteria, when no targeted fix remains, when an iteration gains less than `min_iteration_gain`, when the token
budget runs out, or after 3 iterations. Everything is recorded in `iteration_log.json`.

## When the models run out

A build can lose its models halfway: the run's token budget is spent, or a provider's daily quota is gone and the
fallback does not answer. That is an operating condition, not a bug in the agent, so it never surfaces as a traceback.

- **After the first scored pass**, the remaining optional stages (tournament, ablation, optimisation, red-team) are
  skipped. The run keeps the best agent so far, and the report lists each skipped stage under *Stages that did not run*.
- **Before anything is scored**, the run stops and keeps every finished artifact. It writes `run_halt.json` (stage,
  cause, the provider's retry-after) and a quality report that says *Not built* instead of inventing a score.

Either way, `anchorty resume <agent-id>` continues the build, also after a crash or restart. Finished stages and graded
answers are reused, and the test set stays the same. While tests are scored, each role stays on one model: if that model is
unavailable the build stops rather than mixing answers from two models into one score.

## Demonstrations

| | HR policy assistant | Ship-spares procurement assistant |
|---|---|---|
| Brief | `demos/hr_assistant/brief.txt` | `demos/procurement_assistant/brief.txt` |
| Knowledge | 2 PDFs + 1 DOCX (prose policies) | 1 CSV catalogue + 2 supplier PDFs + 1 DOCX procedure |
| Planted realism | version drift (24 vs 22 days), insurance gap | price/lead-time conflicts, look-alike parts, customs gap |
| Artifacts | `demos/hr_assistant/artifacts/` | `demos/procurement_assistant/artifacts/` |
| Result | 0.825, **not ready**: declines only 4 of 6 out-of-scope questions; catches the outdated-handbook conflict | 0.97, **ready with caveats**: red-team broke 2 of 8 probes |

Each `artifacts/` folder holds `requirements.json`, `grounding_report.json`, `agent_definition.json` (with its
`definitions/` history), `generation_report.json`, `eval_set.json`, `eval_results/iteration_*.json`,
`iteration_log.json`, `scorecard.json`, `quality_report.md`, `judge_calibration.json` and `undertow/` (graph, sealed
predictions, prediction scoring, red-team). Both are unedited outputs of real runs, including the verdicts that say
*not ready*. Scores, token costs and what each run taught us are in [demos/README.md](demos/README.md).
Reproduce with `python scripts/build_demo_documents.py`, then `python scripts/run_demos.py [demo_name]`.

## Testing

```bash
pytest                      # unit, integration, end-to-end (offline) and UI tests
pytest -m live              # 4 checks against the real providers: reachability + one JSON round trip per role
ruff check src frontend tests
```
The end-to-end and UI suites run the *entire* factory offline. A deterministic simulator (`tests/simulator.py`) parses the
committed prompts and returns schema-valid JSON, so orchestration, verification, scoring, optimisation, persistence and
every UI page are exercised without network access.

## Deployment

Streamlit Community Cloud runs `app.py` with `requirements.txt`. The hosted app uses Groq (Ollama isn't available there).
Because Community Cloud storage is ephemeral, it seeds the library with the committed demo agents on first start.
Step-by-step instructions: [deployment/STREAMLIT_CLOUD.md](deployment/STREAMLIT_CLOUD.md).

## Known limitations

- **Free-tier Groq allows roughly 200k tokens per model per day**, refilled continuously. A build with the tournament
  used 241k to 284k tokens (231k without it), so the defaults give each role its own model (its own quota) and leave the tournament off.
  That fits a build comfortably, but not several back to back on the same key. If a quota still runs out, the run stops
  cleanly (see *When the models run out*).
- Generated eval sets are typically 20–30 cases, so one case moves the pass rate by 3–5 points.
- The judge is an LLM. Deterministic checks dominate scoring and calibration results are reported, but subtle
  paraphrase errors can still be misjudged.
- Undertow's predictor starts from documented prior weights; its learned weights improve only as observations accumulate.
- Hosted storage is ephemeral: agents built on Streamlit Cloud disappear on restart unless exported as bundles.
- Scans and photos are read with a small local model (`pip install rapidocr pillow`, included in the server image). It is good with print, not made
  for handwriting, and its numbers should be checked.

## Licence

[MIT](LICENSE). Use it, change it and build on it; keep the copyright notice.
