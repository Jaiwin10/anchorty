"""End-to-end: the full factory pipeline on a small HR corpus with the deterministic simulator LLM."""

from __future__ import annotations

from anchorty.persistence.store import Store
from anchorty.pipeline import BuildOptions, Factory
from anchorty.schemas.agent import AgentDefinition
from anchorty.schemas.evals import EvalSet
from anchorty.utils.jsonx import read_json


def test_full_pipeline_offline(hr_docs, settings, store, sim_client, tmp_path):
    f = Factory(settings=settings, store=store, client=sim_client)
    art = tmp_path / "export"
    res = f.forge("I need an assistant that answers HR policy questions for shore staff.", hr_docs,
                  BuildOptions(tournament=True, redteam=True, ablation=True, export_dir=art))
    assert res.status == "succeeded", res
    for name in ("requirements.json", "grounding_report.json", "agent_definition.json", "eval_set.json", "iteration_log.json",
                 "scorecard.json", "quality_report.md", "generation_report.json", "judge_calibration.json",
                 "undertow/knowledge_graph.json", "undertow/predictions.json", "undertow/prediction_scoring.json",
                 "eval_results/iteration_0.json", "definitions/agent_definition.v1.json"):
        assert (art / name).exists(), name

    definition = AgentDefinition.model_validate(read_json(art / "agent_definition.json"))
    # tool gate: the simulated generator proposed a weather tool for an HR agent; it must be vetoed
    assert "weather" not in [t.tool_id for t in definition.tools]
    gen = read_json(art / "generation_report.json")
    weather = next(d for d in gen["tool_decisions"] if d["tool_id"] == "weather")
    assert weather["attached"] is False and "vetoed" in weather["reason"]
    # parameter clamps applied to the generator's out-of-range suggestions
    assert definition.knowledge.chunking.chunk_size <= 1600
    assert definition.knowledge.retrieval.min_score <= 0.35
    assert definition.knowledge.retrieval.mode == "hybrid"  # CSV present -> forced hybrid

    es = EvalSet.model_validate(read_json(art / "eval_set.json"))
    assert len(es.cases) >= 20
    assert {c.category for c in es.cases} == {"answerable", "edge", "out_of_scope"}

    # groundability: the simulator claimed 'dental insurance' was supported with an invented quote -> downgraded
    g = read_json(art / "grounding_report.json")
    dental = next(t for t in g["topics"] if "dental" in t["topic"])
    assert dental["status"] == "unsupported" and dental["downgraded"] is True
    assert "dental insurance coverage" in definition.refusal_policy.unsupported_topics

    log = read_json(art / "iteration_log.json")
    assert len(log["iterations"]) <= 3
    assert log["eval_set_hash"] == es.frozen_hash
    sc = read_json(art / "scorecard.json")
    assert sc["eval_set_hash"] == es.frozen_hash
    assert sc["readiness"]["status"] in ("ready", "ready_with_caveats", "not_ready")
    report = (art / "quality_report.md").read_text()
    assert "What still fails" in report and "Undertow" in report
    # Undertow found the 24 vs 22 days contradiction between the two documents
    kg = read_json(art / "undertow/knowledge_graph.json")
    assert kg["stats"]["confirmed_contradictions"] >= 1
    preds = read_json(art / "undertow/predictions.json")
    assert len(preds["predictions"]) == len(es.cases)

    # persistence: library, versions and events survive (new Store object on the same DB)
    s2 = Store(settings.db_path)
    agent = s2.get_agent(res.agent_id)
    assert agent and agent["final_score"] is not None
    assert s2.list_versions(res.agent_id)
    assert any("Evaluation pass complete" in e["message"] for e in s2.list_events(agent_id=res.agent_id))
