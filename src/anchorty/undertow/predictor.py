"""Undertow / Failure predictor.

Before the agent answers a single eval question, Undertow scores every case with a probability of failure
and a predicted failure category, using only the knowledge graph and the retriever (no agent call, no judge):

  rank_miss          supporting passage ranks below the agent's top_k for this question
  low_margin         a non-supporting passage scores about as high as the supporting one
  conflict_exposure  supporting passage holds a claim involved in a contradiction
  distractor         supporting passage has a near-duplicate with different numbers
  multi_source       answer needs more than one document
  numeric_load       answer hinges on several exact numbers
  lexical_gap        question vocabulary differs from the passage's
  trap               false premise / ambiguous / incomplete-context question
  oos_proximity      (refusal cases) how close the out-of-scope question sits to real content

After evaluation the predictions are scored against what actually happened (AUROC, precision@k, lift,
Brier score, category accuracy), so the predictor's value is measured rather than asserted. Observations
are appended to a dataset; with enough of them, weights are re-fitted by logistic regression.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from pydantic import BaseModel, Field

from anchorty.retrieval import Retriever
from anchorty.schemas.agent import AgentDefinition
from anchorty.schemas.evals import CaseResult, EvalCase
from anchorty.undertow.graph import KnowledgeGraph
from anchorty.utils.text import fact_support, numbers, quote_in_text, stems

FEATURES = [
    "rank_miss", "low_margin", "conflict_exposure", "distractor", "multi_source", "numeric_load", "lexical_gap", "trap",
    "oos_proximity", "is_refusal_case",
]
PRIOR_WEIGHTS = {
    "bias": -1.7, "rank_miss": 2.3, "low_margin": 0.6, "conflict_exposure": 1.1, "distractor": 0.8, "multi_source": 0.9,
    "numeric_load": 0.5, "lexical_gap": 0.9, "trap": 1.0, "oos_proximity": 1.8, "is_refusal_case": -0.6,
}
MIN_OBS_TO_FIT = 40


class Prediction(BaseModel):
    case_id: str
    risk: float
    predicted_category: str
    features: dict[str, float]
    drivers: list[str] = Field(default_factory=list)


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def locate_supporting_chunks(retriever: Retriever, case: EvalCase) -> list[str]:
    out = []
    for src in case.expected_sources:
        for ch in retriever.index.chunks_for_source(src):
            if any(q and quote_in_text(q, ch.text, threshold=0.8) for q in case.supporting_quotes) or (
                case.expected_facts and sum(fact_support(f, ch.text) >= 0.75 for f in case.expected_facts) >= max(1, len(case.expected_facts) // 2)
            ):
                out.append(ch.chunk_id)
    return out


class Predictor:
    """`retriever` is the agent's own retriever (its chunking and top_k); `graph_retriever` is the analysis
    index the knowledge graph was built on, used to look up conflict/distractor exposure by chunk id."""

    def __init__(
        self,
        graph: KnowledgeGraph,
        retriever: Retriever,
        definition: AgentDefinition,
        graph_retriever: Retriever | None = None,
        weights: dict | None = None,
        weights_source: str = "priors",
    ):
        self.graph = graph
        self.retriever = retriever
        self.graph_retriever = graph_retriever or retriever
        self.definition = definition
        self.weights = weights or PRIOR_WEIGHTS
        self.weights_source = weights_source
        self._conflict_chunks = graph.conflict_chunks(confirmed_only=False)
        self._distractor_chunks = graph.distractor_chunks()

    def features(self, case: EvalCase) -> dict[str, float]:
        cfg = self.definition.knowledge.retrieval
        f = dict.fromkeys(FEATURES, 0.0)
        if case.expected_behavior == "refuse":
            f["is_refusal_case"] = 1.0
            sim, _ = self.retriever.best_similarity(case.question)
            f["oos_proximity"] = max(0.0, min(1.0, (sim - 0.3) / 0.35))
            return f
        ids = locate_supporting_chunks(self.retriever, case)
        if ids:
            ranks = self.retriever.rank_of(case.question, ids, cfg)
            best = min((r for r in ranks.values() if r), default=None)
            f["rank_miss"] = 1.0 if best is None or best > cfg.top_k else 0.0
            qv = self.retriever.index.embed_query(case.question)
            sims = self.retriever.index.all_similarities(qv)
            idset = {self.retriever.index._by_id[i] for i in ids}
            sup = max(float(sims[i]) for i in idset)
            other = max((float(s) for i, s in enumerate(sims) if i not in idset), default=0.0)
            f["low_margin"] = 1.0 if sup - other < 0.03 else 0.0
            gids = set(locate_supporting_chunks(self.graph_retriever, case)) if self.graph_retriever is not self.retriever else set(ids)
            f["conflict_exposure"] = 1.0 if gids & self._conflict_chunks else 0.0
            f["distractor"] = 1.0 if gids & self._distractor_chunks else 0.0
            text = " ".join(self.retriever.index.chunk(i).text for i in ids[:2])  # type: ignore[union-attr]
            qs = stems(case.question)
            f["lexical_gap"] = round(1.0 - (len(qs & stems(text)) / len(qs) if qs else 0.0), 3)
        else:
            f["rank_miss"] = 1.0
        f["multi_source"] = 1.0 if len(set(case.expected_sources)) > 1 else 0.0
        f["numeric_load"] = min(1.0, sum(len(numbers(x)) for x in case.expected_facts) / 3)
        f["trap"] = 1.0 if case.subtype in ("false_premise", "ambiguous", "incomplete_context", "conflict") else 0.0
        return f

    def _category(self, f: dict[str, float]) -> str:
        if f["is_refusal_case"]:
            return "hallucination" if f["oos_proximity"] > 0.35 else "wrong_refusal"
        if f["rank_miss"]:
            return "retrieval_miss"
        if f["conflict_exposure"] or f["distractor"]:
            return "hallucination"
        return "prompt_defect"

    def predict(self, case: EvalCase) -> Prediction:
        f = self.features(case)
        z = self.weights.get("bias", 0.0) + sum(self.weights.get(k, 0.0) * v for k, v in f.items())
        contrib = sorted(((self.weights.get(k, 0.0) * v, k) for k, v in f.items() if v), reverse=True)
        return Prediction(case_id=case.case_id, risk=round(_sigmoid(z), 4), predicted_category=self._category(f), features=f,
                          drivers=[k for c, k in contrib[:3] if c > 0])


# ------------------------------------------------------------------ scoring


def auroc(scores: list[float], labels: list[int]) -> float | None:
    pos = [s for s, y in zip(scores, labels, strict=True) if y]
    neg = [s for s, y in zip(scores, labels, strict=True) if not y]
    if not pos or not neg:
        return None
    wins = sum(1.0 if p > n else 0.5 if p == n else 0.0 for p in pos for n in neg)
    return round(wins / (len(pos) * len(neg)), 4)


def evaluate_predictions(preds: list[Prediction], results: list[CaseResult]) -> dict:
    by_id = {r.case_id: r for r in results}
    rows = [(p, by_id[p.case_id]) for p in preds if p.case_id in by_id]
    if not rows:
        return {"evaluated": 0}
    scores = [p.risk for p, _ in rows]
    labels = [int(not r.passed) for _, r in rows]
    n_fail = sum(labels)
    base_rate = n_fail / len(rows)
    ranked = sorted(rows, key=lambda pr: -pr[0].risk)
    k = max(1, n_fail)
    top = ranked[:k]
    hits = sum(1 for _, r in top if not r.passed)
    precision_k = hits / k
    flagged = [(p, r) for p, r in rows if p.risk >= 0.5]
    tp = sum(1 for _, r in flagged if not r.passed)
    caught_fail = [(p, r) for p, r in rows if not r.passed and p.risk >= 0.5]
    cat_acc = (sum(1 for p, r in caught_fail if p.predicted_category == r.failure_category) / len(caught_fail)) if caught_fail else None
    brier = sum((p.risk - y) ** 2 for (p, _), y in zip(rows, labels, strict=True)) / len(rows)
    # naive baseline: predict by subtype failure rate from the same data (an optimistic, in-sample baseline)
    by_sub: dict[str, list[int]] = {}
    for (_, r), y in zip(rows, labels, strict=True):
        by_sub.setdefault(r.subtype, []).append(y)
    base_scores = [sum(by_sub[r.subtype]) / len(by_sub[r.subtype]) for _, r in rows]
    return {
        "evaluated": len(rows),
        "actual_failures": n_fail,
        "base_failure_rate": round(base_rate, 3),
        "auroc": auroc(scores, labels),
        "subtype_baseline_auroc": auroc(base_scores, labels),
        "precision_at_k": round(precision_k, 3),
        "k": k,
        "lift_over_base_rate": round(precision_k / base_rate, 2) if base_rate else None,
        "flagged_high_risk": len(flagged),
        "flagged_precision": round(tp / len(flagged), 3) if flagged else None,
        "recall_at_0_5": round(len(caught_fail) / n_fail, 3) if n_fail else None,
        "category_accuracy_on_caught_failures": round(cat_acc, 3) if cat_acc is not None else None,
        "brier": round(brier, 4),
        "top_predicted": [{"case_id": p.case_id, "risk": p.risk, "predicted": p.predicted_category, "failed": not r.passed,
                           "actual": r.failure_category, "drivers": p.drivers} for p, r in ranked[: min(10, len(ranked))]],
    }


# ------------------------------------------------------------ learning loop


def append_observations(path: Path, preds: list[Prediction], results: list[CaseResult], domain: str) -> int:
    by_id = {r.case_id: r for r in results}
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open("a", encoding="utf-8") as fh:
        for p in preds:
            r = by_id.get(p.case_id)
            if r is None:
                continue
            fh.write(json.dumps({"domain": domain, "features": p.features, "failed": int(not r.passed), "category": r.failure_category}) + "\n")
            n += 1
    return n


def load_observations(path: Path, exclude_domain: str | None = None) -> list[dict]:
    if not path.exists():
        return []
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [r for r in rows if r.get("domain") != exclude_domain]


def fit_weights(observations: list[dict], l2: float = 0.5, epochs: int = 600, lr: float = 0.3) -> dict | None:
    """L2-regularised logistic regression (batch gradient descent), shrunk toward the documented priors."""
    if len(observations) < MIN_OBS_TO_FIT:
        return None
    X = np.array([[o["features"].get(k, 0.0) for k in FEATURES] for o in observations], dtype=float)
    y = np.array([o["failed"] for o in observations], dtype=float)
    prior = np.array([PRIOR_WEIGHTS[k] for k in FEATURES])
    w = prior.copy()
    b = PRIOR_WEIGHTS["bias"]
    for _ in range(epochs):
        z = X @ w + b
        p = 1 / (1 + np.exp(-z))
        grad_w = X.T @ (p - y) / len(y) + l2 * (w - prior) / len(y)
        grad_b = float(np.mean(p - y))
        w -= lr * grad_w
        b -= lr * grad_b
    out = {k: round(float(v), 4) for k, v in zip(FEATURES, w, strict=True)}
    out["bias"] = round(b, 4)
    return out
