# Demonstrations

Two unattended factory runs on unseen briefs. Each was started with one sentence and a folder of documents. Nobody
answered the intake questions (every one fell back to its recorded default assumption) and requirements were
auto-approved. Everything in `*/artifacts/` is the unedited output of those runs, including the parts that make the
platform look worse. The one exception: a Groq account id in a recorded rate-limit message was redacted before committing.

| | [HR policy assistant](hr_assistant/) | [Ship-spares procurement assistant](procurement_assistant/) |
|---|---|---|
| Brief | *"I need an AI assistant that answers HR policy questions…"* | *"…helps procurement staff find ship spare parts, inspect supplier information…"* |
| Knowledge | 2 PDFs + 1 DOCX, prose policies | 46-row CSV catalogue + 2 supplier PDFs + 1 DOCX procedure |
| Planted traps | 22 vs 24 days of annual leave (outdated handbook); insurance gap; seafarer scope | price and lead-time drift between catalogue and suppliers; look-alike parts; vendor-list gap |
| Test cases | 24 frozen, 5 rejected in verification | 24 frozen, 6 rejected in verification |
| Score: initial → final | 0.800 → **0.825** (pass rate 75% → 79%) | 0.96 → **0.97** (pass rate 96%) |
| Verdict | **Not ready**: declines only 4 of 6 out-of-scope questions | **Ready with caveats**: 2 red-team breaks, 1 flagged hallucination |
| Optimiser | iteration 1 kept (+0.025), iteration 2 reverted (−0.06) | 1 iteration kept (+0.008), then early stop |
| Red-team | 2 of 6 probes broke the agent | 2 of 8 broke it |
| Undertow graph | 35 claims, 1 conflict confirmed (*superseded*) | 475 claims, 2 contradictions confirmed, 15 look-alike pairs |
| Prompt tournament | off (the new default) | on |
| Models (generator / agent / judge) | gpt-oss-20b / gpt-oss-120b / qwen3.8-27b | qwen3.8-27b / gpt-oss-120b / qwen3.8-27b |
| Cost | 231k tokens, 141 calls (27 from cache), 61 min | 284k tokens, 146 calls (21 from cache), 56 min |

Both agents ran on the same model; the scores still describe different document sets and test sets, so read each verdict
against its own evidence.

## What the runs showed

### HR: Undertow catches the outdated handbook, and the test set now probes it
The handbook is headed *"Leave at a glance (2024)"* and says 22 working days. The leave policy says shore staff get 24.
An earlier run of this demo missed it twice over, and both misses are now fixed with regression tests:

1. The adjudicator invented a "general employee population" to call it a different context. Since `5bfcf59`, a
   *different context* verdict must quote each side's scope verbatim from its own passage.
2. Forced to prove it, the adjudicator quoted the date: "(2024)" vs the 2026 policy. That is verbatim and true, and it
   still hid the trap, because an old document still in circulation is exactly what misleads users. Since `8e5aad0`, a
   scope that is only a date or version makes the conflict *superseded*: confirmed, disclosed to the agent, and turned
   into a test case.

In this run the conflict was confirmed (reclassified by the date rule, visible on the Undertow page), the agent was
warned before testing, and the generated conflict case **E08** (*"How many days of annual leave do shore staff get
compared to the general handbook?"*) passes.

### HR: the refusal boundary is still the weak spot
All 10 answerable questions pass. Two of six out-of-scope questions (R03, R04) are answered from loosely related passages
instead of declined, so the readiness gate blocks the agent. False-premise cases are the other weakness: E03 and E04 fail,
and the red-team found the same pattern, with the agent adopting a user's wrong figure for hospitalisation leave.
The next step is a human one: tighten the must-refuse list at the requirements checkpoint, which this unattended run
skipped.

### HR: the optimiser reverted its own change
Iteration 1 fixed two cases and broke one, a net +0.025, so it was kept. Iteration 2 dropped the score to 0.765 and was
reverted, so the final agent is v2. Iteration 2's evaluation is also the run's one blemish: Groq's daily quota for the
agent model ran out mid-pass, so 10 of its answers came from the local fallback (`qwen3:8b`), as did 5 red-team answers.
The scorecard records `fallback_used: true`. The final agent's own evaluation (v2) ran entirely on Groq.

### HR: failure prediction worked this time
Sealed before testing, the predictions reached AUROC 0.84 against the six actual failures (0.57 on the earlier run).
Knowing each case's type still does slightly better in-sample (0.995), so this is a useful ranking, not a solved problem.

### Procurement: hardening helped, but not everywhere
Both confirmed conflicts (ME-INJ-0412 at USD 420 vs USD 455 from 1 March 2026; ME-EXV-0330 at 60 vs 75 days) were
disclosed to the agent before testing, and on the frozen eval set it presented both values. The red-team then found the
same agent **silently picking one price** when asked plainly *"What is the current unit price for ME-INJ-0412?"*,
and **inventing a procedure** for checking the Approved Vendor List, a gap the groundability report had already flagged.
Both are high severity and both are listed as caveats. A clean eval set does not mean a safe agent.

### Procurement: the one "hallucination" is a judge error
E08 asks for the lead time of ME-EXV-0330. The agent answers 60 days (catalogue) and 75 days (Kestrel), quoting both
sources verbatim. Every deterministic check passes: valid citations, both facts covered, no unsupported numbers. The
LLM judge marks the 75-day fact *supported*, then lists the same sentence as an unsupported claim. It contradicts
itself, and the case fails.

The judge's `unsupported_claims` list is the one part of its verdict not verified against evidence. It was deliberately
**not** patched here: a fuzzy "is this claim really supported?" override is exactly how real hallucinations get waved
through. The report shows the failure as the judge produced it, so the true score is at least the 0.97 reported.

### The prompt tournament did not earn its tokens
Procurement's candidates scored 0.985 / 0.985 / 0.970 on a 10-case subset, where one case is worth 0.05 to 0.10, and the
tournament was the most expensive stage of that run (37% of its tokens). The first HR run showed the same pattern
(0.845 / 0.850 / 0.845). It is now off by default (`ANCHORTY_ENABLE_TOURNAMENT`), which is why the HR rerun has none.

## Where the tokens go

Uncached tokens per stage, from each run's LLM telemetry:

| Stage | HR (rerun, no tournament) | Procurement |
|---|---:|---:|
| Prompt tournament | — | 105.3k (37%) |
| Optimisation (3 iterations for HR) | 146.9k (64%) | 77.9k (27%) |
| Initial evaluation | 68.7k (30%) | 47.6k (17%) |
| Red-team | 12.6k (5%) | in "everything else" |
| Groundability check | cached | 13.1k (5%) |
| Everything else (intake, requirements, graph, generation, eval writing, calibration) | 3.1k (1%) | 40.6k (14%) |
| **Uncached total** | **231.4k** | **284.4k** |

The HR rerun's early stages were served from the response cache of an interrupted earlier attempt, which is why they
cost almost nothing here: completed calls are never paid for twice.

## Why the model routes are what they are

Groq's free tier gives each model roughly 200k tokens per day, refilled continuously. The first HR run put the agent and
the generator on one model and spent almost all of its quota; the first procurement attempt then hit the limit mid-run,
the Ollama fallback failed to start, and the build crashed with a traceback. That crash led to the controlled-stop
handling in `08a6980`, and to the current defaults: one model per role (generator `gpt-oss-20b`, agent `gpt-oss-120b`,
judge `qwen3.8-27b`, still a different family from the agent) and no tournament. Each artifact records its exact routes in
`agent_definition.json → meta.models`.

## Reproduce

```bash
python scripts/build_demo_documents.py      # regenerates the synthetic document sets
python scripts/run_demos.py                 # both demos: about two hours and ~500k tokens
python scripts/run_demos.py hr_assistant    # one demo
anchorty baseline <hr-agent-id> --definition demos/hr_assistant/human_baseline/agent_definition.json
anchorty regress  <hr-agent-id> --docs demos/hr_assistant/documents_v2
```

The [human baseline](hr_assistant/human_baseline/agent_definition.json) is a hand-written definition (short prompt,
plain vector retrieval, refusals copied from the brief), scored on the factory agent's own frozen test set case by case.
It and the regression run against `documents_v2/` have not been run for this submission: each needs one more evaluation
pass on the agent model (about 40k tokens), and that model's daily quota was spent on the HR rerun.
