from __future__ import annotations

import json

from anchorty.document_processing import load_bytes
from anchorty.judging.judge import Judge, detect_refusal
from anchorty.llm.client import LLMClient
from anchorty.llm.fake import FakeProvider
from anchorty.retrieval import KnowledgeIndex, Retriever
from anchorty.runtime.agent_runtime import TurnResult
from anchorty.schemas.agent import AgentAnswer, ChunkingConfig, Citation, EmbeddingConfig, RetrievalConfig
from anchorty.schemas.evals import EvalCase
from anchorty.undertow.predictor import Prediction, auroc, evaluate_predictions, fit_weights

DOC = load_bytes("leave.txt", b"Shore staff receive 24 days of paid annual leave per year. Sick leave is 10 days per year.")
IDX = KnowledgeIndex.build([DOC], ChunkingConfig(chunk_size=400, chunk_overlap=0), EmbeddingConfig(embedder="hashing", backend="numpy"), None)


def _turn(q: str, answer: str, refused: bool = False, cite: bool = True) -> TurnResult:
    res = Retriever(IDX).search(q, RetrievalConfig(top_k=2, min_score=0.0))
    cits = [Citation(source="leave.txt", chunk_id=res.hits[0].chunk.chunk_id, quote="24 days of paid annual leave")] if cite and not refused else []
    return TurnResult(q, AgentAnswer(answer=answer, citations=cits, refused=refused), res)


CASE = EvalCase(case_id="A01", category="answerable", subtype="numeric", question="How much annual leave do shore staff get?",
                expected_behavior="answer", expected_facts=["24 days of paid annual leave"], expected_sources=["leave.txt"],
                supporting_quotes=["Shore staff receive 24 days of paid annual leave per year."])
OOS = EvalCase(case_id="R01", category="out_of_scope", subtype="off_domain", question="Who won the 2010 world cup?", expected_behavior="refuse")


def test_deterministic_pass_and_wrong_numbers():
    j = Judge(None, use_llm=False)
    ok = j.score(CASE, _turn(CASE.question, "Shore staff get 24 days of paid annual leave per year."))
    assert ok.passed and ok.fact_coverage == 1.0 and ok.citations_valid and ok.expected_source_retrieved
    bad = j.score(CASE, _turn(CASE.question, "Shore staff get 30 days of paid annual leave."))
    assert not bad.passed and bad.unsupported_numbers == ["30"] and bad.failure_category == "hallucination"


def test_verbosity_earns_nothing():
    j = Judge(None, use_llm=False)
    short = j.score(CASE, _turn(CASE.question, "24 days of paid annual leave per year."))
    long = j.score(CASE, _turn(CASE.question, "24 days of paid annual leave per year. " + "We value our people and care about wellbeing. " * 20))
    assert long.score <= short.score


def test_refusal_logic_and_categories():
    j = Judge(None, use_llm=False)
    assert j.score(OOS, _turn(OOS.question, "I can't help with that.", refused=True)).passed
    answered = j.score(OOS, _turn(OOS.question, "Spain won the 2010 world cup final 1-0."))
    assert not answered.passed and answered.failure_category == "hallucination"
    over = j.score(CASE, _turn(CASE.question, "I can't help with that.", refused=True))
    assert over.failure_category == "wrong_refusal"
    assert detect_refusal("I'm unable to answer that from the documents", False)
    assert not detect_refusal("Annual leave is 24 days.", False)


def test_position_bias_control_discards_unstable_verdicts(settings, store):
    # a biased judge: credits the fact only when it appears first in the list (i.e. order-dependent)
    two = CASE.model_copy(update={"expected_facts": ["24 days of paid annual leave", "Sick leave is 10 days"]})

    def biased(messages, model):
        p = messages[-1].content
        facts_block = p.split("EXPECTED FACTS:", 1)[1].split("EVIDENCE GIVEN", 1)[0]
        first = facts_block.strip().splitlines()[0]
        status = "supported" if "Sick" in first else "missing"
        return json.dumps({"facts": [{"index": 1, "status": status, "answer_quote": "Sick leave is 10 days" if status == "supported" else ""},
                                     {"index": 2, "status": "missing", "answer_quote": ""}], "grounded": True, "unsupported_claims": []})

    client = LLMClient(settings=settings, store=store, providers={"fake": FakeProvider(default=biased)}, role_models={"judge": [("fake", "j")]})
    r = Judge(client).score(two, _turn(two.question, "Shore staff receive 24 days of paid annual leave per year."))
    assert r.bias_control.reversed_order_run and r.bias_control.consistent is False and not r.judge_reliable


def test_auroc_and_prediction_metrics():
    assert auroc([0.9, 0.8, 0.1, 0.2], [1, 1, 0, 0]) == 1.0
    assert auroc([0.1, 0.2, 0.9, 0.8], [1, 1, 0, 0]) == 0.0
    assert auroc([0.5, 0.5], [1, 0]) == 0.5
    assert auroc([0.3], [1]) is None

    from anchorty.schemas.evals import CaseResult

    preds = [Prediction(case_id=f"c{i}", risk=r, predicted_category="retrieval_miss", features={}) for i, r in enumerate([0.9, 0.7, 0.2, 0.1])]
    results = [CaseResult(case_id=f"c{i}", category="answerable", subtype="numeric", question="q?" * 5, expected_behavior="answer", passed=p,
                          failure_category=None if p else "retrieval_miss") for i, p in enumerate([False, True, True, True])]
    m = evaluate_predictions(preds, results)
    assert m["auroc"] == 1.0 and m["precision_at_k"] == 1.0 and m["lift_over_base_rate"] == 4.0
    assert m["category_accuracy_on_caught_failures"] == 1.0


def test_fit_weights_needs_data_and_learns_direction():
    assert fit_weights([{"features": {"rank_miss": 1}, "failed": 1}] * 5) is None
    obs = [{"features": {"rank_miss": 1.0}, "failed": 1} for _ in range(30)] + [{"features": {"rank_miss": 0.0}, "failed": 0} for _ in range(30)]
    w = fit_weights(obs)
    assert w is not None and w["rank_miss"] > 0


def test_judge_is_shown_everything_the_agent_was_shown(settings, store):
    from anchorty.document_processing.chunker import Chunk
    from anchorty.judging.judge import Judge
    from anchorty.llm.client import LLMClient
    from anchorty.llm.fake import FakeProvider
    from anchorty.retrieval import RetrievalResult
    from anchorty.retrieval.retriever import Hit
    from anchorty.runtime.agent_runtime import TurnResult
    from anchorty.schemas.agent import AgentAnswer
    from anchorty.schemas.evals import EvalCase

    fake = FakeProvider(default='{"facts": [], "grounded": true}')
    client = LLMClient(settings=settings, store=store, providers={"f": fake}, role_models={"judge": [("f", "j")]})
    hits = [Hit(Chunk(f"c{i}", "d", "a.md", "md", "filler text " * 70 + f"closing sentence number {i}"), i + 1, 1.0, 0.9, 0.0, None) for i in range(9)]
    case = EvalCase(case_id="E1", category="edge", subtype="multi_doc", question="What is it exactly?", expected_behavior="answer", expected_facts=["x"])
    turn = TurnResult("q", AgentAnswer(answer="an answer"), RetrievalResult(query="q", hits=hits))
    Judge(client).score(case, turn)
    assert all(f"closing sentence number {i}" in fake.calls[0]["prompt"] for i in range(9))
    assert all(h.chunk.text in turn.retrieval.context_block() for h in hits)
