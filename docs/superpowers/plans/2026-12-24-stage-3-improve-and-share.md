# Stages 3 and 4: Improve and Share Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An agent can be changed, retested and compared without going offline, and shared with proof of how good it is.

**Architecture:** Every finished build is frozen as a numbered version with its own files and results. Visitors and owners always talk to the current version while a newer one is being tested. A retest keeps every old test that still holds and writes new ones only for what changed.

**Tech Stack:** as stage 2, nothing new.

**Spec:** docs/superpowers/specs/2026-12-24-hosted-agent-builder-design.md, "Keep improving" and "Share"

## Global Constraints
- Scores from different test sets are never presented as comparable.
- Sharing is off by default and can be switched off at any time. The quoting warning is confirmed before a link exists.
- A "not ready" agent can be shared; its page says so.
- Questions, quotes and file names stay off the proof page unless the owner shows them.
- Every shared agent has a daily message cap and a per-visitor rate limit.
- A correction becomes a test only after its evidence is found in the files.
- Fields already in docs/API.md keep their meaning.

## Review Focus
1. Files change while visitors are chatting: they keep getting the last tested version.
2. A correction the files don't support: refused with a reason, never silently accepted.
3. A public visitor hits a key problem of the owner: they learn nothing about the key.
4. A retest after removing a file: tests about it are listed as out of date, not as failures.
5. Restoring a version, then retesting: rulings and corrections made since are not lost.

### Task 1: Retest engine
`pipeline/retest.py`, `evaluation/generator.py`, `pipeline/factory.py`; tests `tests/unit/test_retest.py`
**Produces:** `Correction`, `find_evidence(question, answer, index)`, `prepare_retest(factory, ws, docs, run_id)`, `EvalSetGenerator.generate(..., carried, fresh_sources)`

### Task 2: Versions
`server/releases.py`, `server/db.py`, `server/worker.py`, `server/views.py`, `server/app.py`; tests `tests/server/test_improve.py`
**Produces:** job kind `retest`; `serving(agent) -> Workspace`; routes for files on a finished agent, corrections, comparison, restore

### Task 3: Public link and proof page
`server/share.py`, `server/app.py`; tests `tests/server/test_share.py`

### Task 4: Embed and API keys
same files; `POST /api/v1/ask`, framing allowed only for shared agents that switched it on

### Task 5: Docs, live check
