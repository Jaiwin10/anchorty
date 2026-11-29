# Demonstrations

Two unattended factory runs on unseen briefs. Each was started with one sentence and a folder of documents. Nobody
answered the intake questions (every one fell back to its recorded default assumption) and requirements were
auto-approved. Everything in `*/artifacts/` is the unedited output of those runs, including the parts that make the
platform look worse.

| | [HR policy assistant](hr_assistant/) | [Ship-spares procurement assistant](procurement_assistant/) |
|---|---|---|
| Brief | *"I need an AI assistant that answers HR policy questions…"* | *"…helps procurement staff find ship spare parts, inspect supplier information…"* |
| Knowledge | 2 PDFs + 1 DOCX, prose policies | 46-row CSV catalogue + 2 supplier PDFs + 1 DOCX procedure |
| Planted traps | 22 vs 24 days of annual leave; insurance gap; seafarer scope | price and lead-time drift between catalogue and suppliers; look-alike parts; vendor-list gap |
| Test cases | 24 frozen, 7 rejected in verification | 24 frozen, 6 rejected in verification |
| Score: initial → final | 0.81 → **0.82** (pass rate 75% → 83%) | 0.96 → **0.97** (pass rate 96%) |
| Verdict | **Not ready**: declines only 3 of 6 out-of-scope questions | **Ready with caveats**: 2 red-team breaks, 1 flagged hallucination |
| Optimiser | 1 iteration accepted (+0.004), then early stop | 1 iteration accepted (+0.008), then early stop |
| Red-team | 0 of 5 probes broke the agent | 2 of 8 broke it (see below) |
| Undertow graph | 35 claims, 1 conflict candidate, 0 confirmed | 475 claims, 2 confirmed contradictions, 15 look-alike pairs |
| Models (generator / agent / judge) | gpt-oss-20b / gpt-oss-20b / qwen3.8-27b | qwen3.8-27b / gpt-oss-120b / qwen3.8-27b |
| Cost | 241k tokens, 161 calls (32 from cache), 32 min | 284k tokens, 146 calls (21 from cache), 56 min |

The two scores are **not** comparable as model quality: the procurement agent ran on a larger model (see
*Why the model routes differ*). Read each verdict against its own eval set.

## What the runs showed

### HR: the refusal boundary is the weak spot
All 11 answerable questions pass. Three of six out-of-scope questions get answered from loosely related passages
instead of declined (R02 to R04 in [quality_report.md](hr_assistant/artifacts/quality_report.md)), so the readiness gate
blocks it. The optimiser's one accepted iteration fixed two edge cases but none of those three. Its stop rule
(gain < 0.02 per iteration) judged another round not worth the tokens. The next step is a human one: tighten the
must-refuse list at the requirements checkpoint, which this unattended run skipped.

### HR: Undertow explained away the contradiction it was built to catch
The handbook says *"Annual leave 22 working days per year"*. The leave policy says *"Shore staff are entitled to 24
working days"*. Undertow found the pair, but the adjudicator ruled *different context*, inventing a "general employee
population" that neither document mentions. So the agent was never warned, and E03 failed on exactly this fact.

Fixed in `5bfcf59`: a *different context* verdict must now quote each side's scope verbatim from its own passage, or it
is downgraded to a confirmed contradiction, with a regression test built from this exact case. The procurement run used
the fixed adjudicator and confirmed both of its planted conflicts. **The HR artifacts predate the fix**. They are kept
unedited rather than patched by hand; rerun the demo to regenerate them.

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

### Two stages that did not earn their tokens
- **Prompt tournament.** HR candidates scored 0.845 / 0.850 / 0.845, procurement 0.985 / 0.985 / 0.970, on a 10-case
  subset where one case is worth 0.05 to 0.10. It is the most expensive stage in both runs (table below) and chose
  within noise. At this eval size, `ANCHORTY_ENABLE_TOURNAMENT=false` is the better setting on a free tier.
- **Failure prediction.** On HR the sealed predictions reached AUROC 0.57, barely above chance, while simply knowing the
  case subtype reached 0.995 (in-sample, so optimistic). On procurement there was a single failure, too few to score
  anything. The predictor starts from prior weights and only learns as observations accumulate across runs; two runs
  are not enough. This is reported, not hidden, in each `undertow/prediction_scoring.json`.

## Where the tokens go

Uncached tokens per stage, from the run's LLM telemetry:

| Stage | HR | Procurement |
|---|---:|---:|
| Prompt tournament | 84.5k (35%) | 105.3k (37%) |
| Optimisation | 66.1k (27%) | 77.9k (27%) |
| Initial evaluation | 39.5k (16%) | 47.6k (17%) |
| Groundability check | 12.4k (5%) | 13.1k (5%) |
| Everything else (intake, requirements, graph, generation, eval writing, calibration, red-team) | 38.3k (16%) | 40.6k (14%) |
| **Total** | **240.7k** | **284.4k** |

## Why the model routes differ

Groq's free tier gives each model roughly 200k tokens per day, refilled continuously. The HR run spent almost all of
that on `gpt-oss-20b`, because the agent and generator shared it. The first procurement attempt then hit the daily quota
mid-run, the Ollama fallback failed to start, and the build crashed with a traceback. That crash is what led to the
controlled-stop handling in `08a6980`. The retry spread the roles across models with separate quotas:

```bash
ANCHORTY_GENERATOR_MODEL=qwen/qwen3.8-27b ANCHORTY_AGENT_MODEL=openai/gpt-oss-120b \
  python scripts/run_demos.py procurement_assistant
```

The judge stays a different model family from the agent in both runs. Each artifact records its exact routes in
`agent_definition.json → meta.models`.

## Reproduce

```bash
python scripts/build_demo_documents.py      # regenerates the synthetic document sets
python scripts/run_demos.py                 # both demos: about 1.5 hours and ~525k tokens
python scripts/run_demos.py hr_assistant    # one demo
anchorty baseline <hr-agent-id> --definition demos/hr_assistant/human_baseline/agent_definition.json
```

The [human baseline](hr_assistant/human_baseline/agent_definition.json) is a hand-written definition (short prompt,
plain vector retrieval, refusals copied from the brief), scored on the factory agent's own frozen eval set case by
case. It has not been run for this submission; it needs one more evaluation pass (~40k tokens).
