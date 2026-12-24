# Stage 2: Hosted Service Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Many people can build and chat with private agents on one deployment, through an API any interface can use.

**Architecture:** FastAPI in one process, builds in a worker process, both on the same SQLite file and data folder. A database queue with leases hands jobs over, so either process can die. Each user gets their own AI client built from their own key.

**Tech Stack:** FastAPI, uvicorn, cryptography (Fernet), SQLite, Docker.

**Spec:** docs/superpowers/specs/2026-12-24-hosted-agent-builder-design.md; needs of the interface: docs/superpowers/specs/2026-12-24-interface-design.md on `claude/frontend`

## Global Constraints
- Every read and write checks ownership. Someone else's agent looks exactly like one that doesn't exist (404).
- Keys are encrypted at rest and never returned or logged; the API shows provider, last four characters and status.
- No custom provider addresses on the hosted app.
- Free builds paid by the site default to zero.
- Guest work is deleted after 24 hours. Uploads: 25 MB a file, 20 files, 100 MB an agent.
- Errors carry a stable code: `{"error": {"code", "message"}}`.

## Review Focus
1. Two workers, or one restarted worker, picking up the same build: exactly one runs it.
2. A guest signs in halfway through a build: the agent moves with them.
3. Upload names with paths, duplicates or odd characters.
4. The key is deleted or refused while a build is waiting: the build pauses with a reason.
5. The event stream reconnects: nothing missed, nothing repeated.

### Task 1: Engine hooks
`llm/groq.py`, `llm/client.py`, `llm/context.py`, `pipeline/factory.py`, `evaluation/runner.py`, `undertow/redteam.py`, `persistence/store.py`
**Produces:** `RunCancelledError`; `Factory(should_stop=fn(run_id) -> bool)`; `LLMClient(cache_scope=str)`, `Store.cache_delete_scope(scope)`; event `data["type"]`: `draft_ready, conflicts_found, question, score, repair, attack, stopped, done`; providers `openai`, `openrouter`

### Task 2: Users, ownership, keys, free pool
`server/config.py`, `server/db.py`, `server/providers.py`; tests `tests/server/test_accounts.py`

### Task 3: Queue and worker
`server/jobs.py`, `server/worker.py`; tests `tests/server/test_jobs.py`

### Task 4: API
`server/auth.py`, `server/limits.py`, `server/views.py`, `server/app.py`; tests `tests/server/test_api.py`, `tests/server/test_isolation.py` (walks every route in the app, so a new route without an ownership check fails)

### Task 5: Ship it
`server/run.py`, `Dockerfile`, `docs/API.md`, `docs/HOSTING.md`; a real server and worker, killed mid-build
