"""Test questions run in parallel, and an interrupted pass keeps every answer it already paid for."""

from __future__ import annotations

import threading
import time

import pytest

from anchorty.document_processing.loaders import load_folder
from anchorty.evaluation.runner import EvalRunner
from anchorty.judging.judge import Judge
from anchorty.llm import LLMUnavailableError, RunContext, run_scope
from anchorty.llm.context import current_run
from anchorty.pipeline.checkpoint import CaseLedger, Checkpoints
from anchorty.runtime import AgentRuntime
from anchorty.schemas.agent import (
    AgentDefinition,
    EmbeddingConfig,
    GenerationMeta,
    KnowledgeConfig,
    KnowledgeSource,
    PromptSection,
    RetrievalConfig,
    ToolBinding,
)
from anchorty.schemas.evals import EvalCase, EvalSet
from anchorty.tools.base import ToolError
from anchorty.utils.parallel import parallel_map


def _runtime(docs_dir, client, tools=()):  # noqa: ANN001, ANN202
    docs = load_folder(docs_dir)
    return AgentRuntime(AgentDefinition(
        agent_id="t-agent", name="Test", purpose="p", audience="a", tone="t",
        prompt_sections=[PromptSection(id=i, title=i, text="x") for i in ("identity", "grounding", "refusals", "format")],
        knowledge=KnowledgeConfig(sources=[KnowledgeSource(doc_id=d.doc_id, filename=d.filename, kind=d.kind, sha256=d.sha256) for d in docs],
                                  embedding=EmbeddingConfig(embedder="hashing", backend="numpy"), retrieval=RetrievalConfig(min_score=0.0)),
        tools=[ToolBinding(tool_id=t, justification="needed here") for t in tools], meta=GenerationMeta(factory_version="t")), docs, client)


def _cases(n: int) -> EvalSet:
    return EvalSet(agent_id="t-agent", frozen_hash="h", cases=[
        EvalCase(case_id=f"A{i:02d}", category="answerable", subtype="numeric", question=f"How many days of annual leave, variant {i}?",
                 expected_behavior="answer", expected_facts=["24 days"], expected_sources=["leave_policy.txt"]) for i in range(n)])


def test_map_keeps_order_overlaps_and_shares_the_run_context():
    gate = threading.Barrier(3, timeout=5)  # only passes if three calls really are in flight together

    def fn(i: int) -> tuple[int, str]:
        gate.wait()
        time.sleep(0.01 * (3 - i))
        current_run().add_usage(10, cached=False)
        return i, current_run().run_id

    with run_scope(RunContext(run_id="r1")) as ctx:
        assert parallel_map(fn, [0, 1, 2], workers=3) == [(0, "r1"), (1, "r1"), (2, "r1")]
        assert ctx.tokens_used == 30


def test_results_keep_question_order(hr_docs, sim_client):
    rt, seen = _runtime(hr_docs, sim_client), []
    run = EvalRunner(Judge(sim_client), workers=4).run(rt, _cases(9), 0, on_progress=lambda i, n, _r: seen.append((i, n)))
    assert [r.case_id for r in run.results] == [f"A{i:02d}" for i in range(9)]
    assert seen == [(i, 9) for i in range(1, 10)]


def test_losing_the_model_mid_pass_keeps_answers_and_scores_nothing_as_failed(hr_docs, sim_client, tmp_path):
    rt, es = _runtime(hr_docs, sim_client), _cases(8)
    fake = sim_client.provider("fake")

    def dies_at_five(m, _model):  # noqa: ANN001, ANN202
        raise LLMUnavailableError("tokens per day")

    fake.routes.insert(0, ("variant 5", dies_at_five))
    ledger = tmp_path / "cases.jsonl"
    with pytest.raises(LLMUnavailableError):
        EvalRunner(Judge(sim_client), workers=2, ledger=CaseLedger(ledger)).run(rt, es, 0)
    saved = len(ledger.read_text().splitlines())
    assert saved >= 4 and '"runtime_error": "' not in ledger.read_text()

    with ledger.open("a") as fh:
        fh.write('{"key": "half a li')  # the process was killed while writing
    fake.routes.pop(0)
    before = len(fake.calls)
    run = EvalRunner(Judge(sim_client), workers=2, ledger=CaseLedger(ledger)).run(rt, es, 0)
    asked = [c for c in fake.calls[before:] if "QUESTION: How many days" in c["prompt"] and c["model"] == "sim-agent"]
    assert len(run.results) == 8 and len(asked) == 8 - saved
    assert len(CaseLedger(ledger)._rows) == 8


def test_tool_limits_are_per_answer(hr_docs, sim_client):
    rt = _runtime(hr_docs, sim_client, tools=["calculator"])
    a, b = rt.tools.for_turn(), rt.tools.for_turn()
    for _ in range(3):
        a.call("calculator", {"expression": "1+1"})
    with pytest.raises(ToolError, match="limit"):
        a.call("calculator", {"expression": "1+1"})
    b.call("calculator", {"expression": "1+1"})


def test_checkpoint_is_ignored_when_its_inputs_changed(tmp_path):
    c = Checkpoints(tmp_path)
    c.put("graph", {"claims": 3}, "docs-v1")
    assert c.get("graph", "docs-v1") == {"claims": 3}
    assert c.get("graph", "docs-v2") is None and c.get("other") is None
