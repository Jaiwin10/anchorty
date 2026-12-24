# Undertow — design notes

> *An undertow is the current beneath the surface that pulls swimmers out even when the water looks calm.*
> Undertow finds the places in a knowledge base where an agent that looks fine will be pulled under.

## 1. Concept selection

Five technically distinct ideas were considered for ANCHORTY's signature capability. Each was scored 1–5 on originality,
technical depth, feasibility under tight constraints (small open models, free-tier rate limits), usefulness to
an agent engineer, demonstration value, and how tightly it integrates with the nine required modules.

| # | Concept | Orig. | Depth | Feasible | Useful | Demo | Integr. | Total |
|---|---|---|---|---|---|---|---|---|
| 1 | **Predictive failure intelligence**: claim graph + pre-evaluation failure prediction, scored against reality | 5 | 5 | 4 | 5 | 5 | 5 | **29** |
| 2 | Counterfactual configuration lab: re-run the eval set under alternative retrieval/prompt settings to attribute score to components | 4 | 4 | 2 | 4 | 4 | 4 | 22 |
| 3 | Metamorphic testing: paraphrase/negate/reorder questions and require invariant answers | 3 | 4 | 3 | 4 | 3 | 4 | 21 |
| 4 | Multi-agent review board: specialised critics debate the agent before release | 3 | 3 | 3 | 3 | 4 | 3 | 19 |
| 5 | Capability map: calibrated per-topic know / partly-know / must-abstain map with confidence calibration | 4 | 4 | 3 | 4 | 3 | 4 | 22 |

**Why #1.** It answers the question a reviewer would actually ask — *"can the system tell me where my agent will fail
before I find out the hard way?"* — and it produces a falsifiable number (does the predicted-risk ranking separate the
cases that later failed?). It also reuses and strengthens the core pipeline instead of sitting beside it: its graph hardens
the generated agent, its contradictions become eval cases, its predictions are tested by the judge, and its attacks
probe the final agent. Counterfactual analysis (#2) was the runner-up but multiplies full evaluation passes, which free-tier
rate limits make impractical for an unattended review run; a single, cheap form of it survives as the **ablation**.
Ideas #3 and #5 are partly absorbed: false-premise mutation is a metamorphic test, and the predictor's per-case risk is a
capability estimate.

## 2. Architecture

```
chunks ──► claim extraction ──► verified claims ──► entity linking ──► cross-document entities
            (LLM for prose,       (quote must           │
             deterministic CSV)    occur in chunk)      ├─► contradiction candidates (deterministic: same subject+attribute,
                                                        │     disjoint numbers or opposite rules, different chunks) ──► LLM adjudication
                                                        │     ("different context" needs verbatim scope quotes from both sides,
                                                        │      else it is downgraded to a confirmed contradiction;
                                                        │      date/version-only scopes become "superseded" = confirmed)
embeddings ──► pairwise similarity ≥ 0.80 with different numbers ──► distractor pairs
                                                        │
                    ┌───────────────────────────────────┴───────────────────────────┐
                    ▼                                                               ▼
   pre-flight hardening of the agent definition                   graph-derived eval cases (confirmed contradictions)
                    │
   eval set ──► feature extraction (graph + agent retriever) ──► logistic risk + category ──► SEALED predictions.json
                                                                                                   │
   initial evaluation (judge) ────────────────────────────────────────────────────────────────────►│ scoring:
                                                                                                   AUROC, precision@k,
   final agent ──► red-team probes (contradiction, mutated false premise, gap, look-alike) ──► break rate, findings
```

### Features (all computable without calling the agent)

| Feature | Meaning | Prior weight |
|---|---|---|
| `rank_miss` | the passage that answers the case ranks below the agent's `top_k` (agent's own retriever) | 2.3 |
| `low_margin` | a non-supporting passage scores within 0.03 of the supporting one | 0.6 |
| `conflict_exposure` | the supporting passage holds a claim in a contradiction candidate | 1.1 |
| `distractor` | the supporting passage has a look-alike twin with different numbers | 0.8 |
| `multi_source` | the answer needs more than one document | 0.9 |
| `numeric_load` | number of exact figures the answer must carry (scaled) | 0.5 |
| `lexical_gap` | share of question terms absent from the supporting passage | 0.9 |
| `trap` | false premise / ambiguous / incomplete context / conflict question | 1.0 |
| `oos_proximity` | for refusal cases: how close the question is to real content | 1.8 |
| `is_refusal_case` | refusal cases are usually easier | −0.6 |
| bias | | −1.7 |

Priors encode engineering experience, not fitted data, and are documented as such. After every run the (features,
outcome) pairs are appended to `data/undertow/observations.jsonl`; once 40+ observations from *other* agents exist,
weights are re-fitted with L2-regularised logistic regression shrunk toward the priors. The weights' source
(`priors` or `learned`) is recorded with each sealed prediction set.

### Predicted category
`retrieval_miss` if the passage is out of reach; `hallucination` if the answer sits on a contradiction or look-alike (or a
refusal case sits close to real content); `wrong_refusal` for refusal cases far from content; otherwise `prompt_defect`.
Category accuracy is measured on the failures the predictor caught.

## 3. Rulings
Undertow can prove that two documents disagree, not which one is right. The owner can rule: one statement is correct, both
apply in different situations, or skip. A build never waits for this. Rulings are read when the tests have been written, and
one made later is applied by `anchorty resume`. A ruling
- is stored in `owner_rulings`, a field the optimiser cannot edit, and rendered last in the system prompt;
- drops generated tests that expect the overruled statement and tests the conflict against the chosen one, under a new
  test-set hash;
- turns the red-team probe for that conflict into a check that the agent follows the ruling.

## 4. Honesty mechanisms
- **Sealing:** predictions are written and hashed before the initial evaluation; the hash appears in the scorecard.
- **Baselines:** AUROC is reported next to random (0.5) and a subtype-only baseline computed *in-sample*, which is
  deliberately optimistic — beating it is hard, and the report says so.
- **Quote verification** for every claim, so the graph is built only from text that exists.
- **Hardening is measured, not assumed:** the ablation runs the same frozen eval set with and without Undertow's changes.
- **Red-team pass checks are deterministic** (number presence/absence, refusal detection), not LLM opinions.

## 5. Limits
- Conflicts are found when numbers differ or rules oppose each other (required, optional, allowed, forbidden). Other wording
  disagreements, such as "paid by cheque" vs "paid by transfer", are not flagged.
- Two passages are only compared if they name their subject in similar words.
- With 20–30 cases per run, AUROC has wide confidence intervals; trends across runs matter more than one value.
- The predictor's priors are hand-set; learned weights need observations from several agents.
