# Recording guide

A route through the app for a recorded demonstration, built from the assignment's own structure (nine core requirements,
then the stretch goals). Each step names the page, what to point at, and the claim it proves. Every number shown comes
from the committed demo artifacts, so the recording does not depend on a model being reachable, except the optional
live steps, which are marked.

## Before recording

```bash
ANCHORTY_DATA_DIR=data/showcase streamlit run app.py      # clean workspace: only the two demo agents
```

Open http://localhost:8501 at a 1440×900 or larger window. The first page load takes a few seconds (embedding model).
If you plan a live chat or a live build, check **Settings**: Groq should read *reachable*. A free Groq key allows about
200k tokens per model per day, and one full build uses most of that, so do not build anything earlier the same day.

## Route (about 8 minutes)

| # | Page | Point at | What it proves (assignment item) |
|---|---|---|---|
| 1 | **Overview** | the eight-stage strip, then the Agents table | What Anchorty is; two demos with real scores and readiness, one *not ready* (item 7: "a factory that explains its 78% is hired") |
| 2 | **Guided walkthrough** → *HR Policy Assistant* | step 01 brief and documents | One paragraph plus a folder is the whole input |
| 3 | same page, step 02 | clarifying questions, must-answer / must-refuse counts | **1 · Intake interviewer** (≤ 5 questions, defaults recorded as assumptions) |
| 4 | same page, step 03 | supported / partial / unsupported, the gaps line | **2 · Groundability guard**: gaps become refusal rules before any agent exists |
| 5 | same page, step 04 | the tool table: nothing attached for HR, the date tool vetoed | **3 · Agent generator** attaches only what the brief needs. Switch *Working on* to Meridian Spares: only `csv_lookup` |
| 6 | **Evaluations** | category chart, then select a failing row | **4 · Eval generator** (generated, verified, frozen; rejections counted) and **5 · Judge**: expected facts beside the agent's answer, deterministic checks, order-reversal note |
| 7 | **Optimization** | score chart, iteration card: diagnosis → targeted change → kept/reverted | **6 · Critic–optimizer**: four failure categories, targeted fixes, ≤ 3 iterations, every change logged |
| 8 | **Undertow** → Conflicts tab | the two quoted values side by side and the verdict | Contradictions found before testing; *superseded* = an outdated document still in circulation |
| 9 | Undertow → Predicted vs actual | the chart and the *Honest reading* note | Predictions sealed before testing and scored afterwards, including when they were weak |
| 10 | Undertow → Red-team (Meridian Spares) | the broken probes | A clean test set does not mean a safe agent |
| 11 | **Reports** | readiness strip, then *What still fails, and why* | **7 · Honest reporting** with blocking reasons, caveats, cost |
| 12 | Reports → Artifacts | *Download all artifacts (.zip)* | **9 · Two full demonstrations**, complete artifacts committed |
| 13 | **Agent runtime** | click a *Try a question* button *(live, needs Groq)* | **8 · Runnable product**: a generic runner with verified citations; ask something out of scope to show a refusal |
| 14 | **Agent library** | tool decisions, version diff, Import bundle | Bundles export and import; definitions are declarative and versioned |

Stretch goals to mention in passing: prompt tournament (Optimization page, Meridian Spares), budget enforcement and
early stopping (the stop reason on the Optimization page), human checkpoint (Create agent step 3), regression mode and
the human baseline (Reports tabs), Streamlit UI and the deployment guide (`deployment/STREAMLIT_CLOUD.md`).

## Optional live segment

*Create agent → Use a bundled demo folder → Run unattended* starts a real build and shows the stage tracker. A full
build takes 30 to 50 minutes on the free tier, so start it, show the first stages, and cut to the stored result.

## If something goes wrong on camera

- **Runtime says live answers are unavailable:** the provider is unreachable or the quota is spent. Use the Evaluations
  page instead: it shows the agent's recorded answers with their citations.
- **A build stops early:** that is the controlled stop working. The page and the report explain which stage stopped and why.
