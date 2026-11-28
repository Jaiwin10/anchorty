"""Losing the models mid-run is an operating condition, not a crash.

Reproduces the failure seen on a real free-tier run: Groq's daily token quota ran out during eval generation and the
Ollama fallback failed to start, which used to surface as a raw LLMUnavailableError traceback.
"""

from __future__ import annotations

from anchorty.llm.base import LLMUnavailableError
from anchorty.pipeline import BuildOptions, Factory
from anchorty.pipeline.halt import describe
from anchorty.utils.jsonx import read_json

QUOTA = ("All providers failed for role 'generator': groq:openai/gpt-oss-20b -> Rate limit reached for model "
         "`openai/gpt-oss-20b` in organization `org_01abcDEF` service tier `on_demand` on tokens per day (TPD): "
         "Limit 200000, Used 198899, Requested 1942. Please try again in 6m3.312s. | ollama:qwen3:8b -> Ollama error 500")
BRIEF = "I need an assistant that answers HR policy questions for shore staff."


def _fail_on(client, trigger: str) -> None:
    def boom(_m, _model):  # noqa: ANN001, ANN202
        raise LLMUnavailableError(QUOTA)

    client.provider("fake").routes.insert(0, (trigger, boom))


def test_quota_loss_before_scoring_stops_cleanly(hr_docs, settings, store, sim_client, tmp_path):
    _fail_on(sim_client, "writing HARD test questions")  # the multi-document eval prompt, where the real run died
    out = tmp_path / "export"
    res = Factory(settings=settings, store=store, client=sim_client).forge(BRIEF, hr_docs, BuildOptions(export_dir=out))

    assert res.status == "stopped_quota" and res.final_score is None
    halt = read_json(out / "run_halt.json")
    assert halt["kind"] == "daily_quota" and halt["stage"] == "eval_generation"
    assert halt["retry_after"] == "6m3.312s"
    assert "org_01abcDEF" not in halt["detail"]  # provider org ids never land in committed artifacts
    assert "undertow_graph" in halt["finished_stages"] and "generation" in halt["finished_stages"]
    assert (out / "requirements.json").exists() and (out / "undertow/knowledge_graph.json").exists()
    report = (out / "quality_report.md").read_text()
    assert "Not built" in report and "no score to report" in report
    assert store.get_agent(res.agent_id)["status"] == "stopped_quota"


def test_quota_loss_after_scoring_keeps_the_scored_agent(hr_docs, settings, store, sim_client, tmp_path):
    _fail_on(sim_client, "ANCHORTY's critic")  # optimiser loses its model after iteration 0 was scored
    out = tmp_path / "export"
    res = Factory(settings=settings, store=store, client=sim_client).forge(
        BRIEF, hr_docs, BuildOptions(tournament=False, redteam=False, export_dir=out))

    assert res.status == "stopped_quota" and res.final_score is not None
    sc = read_json(out / "scorecard.json")
    assert [h["stage"] for h in sc["skipped_stages"]] == ["optimization"]
    assert "stopped:" in read_json(out / "iteration_log.json")["stop_reason"]
    report = (out / "quality_report.md").read_text()
    assert "## Stages that did not run" in report and "**optimization**" in report
    assert not (out / "run_halt.json").exists()


def test_describe_classifies_halts():
    assert describe(LLMUnavailableError(QUOTA), "x").kind == "daily_quota"
    down = describe(LLMUnavailableError("groq -> connect timeout | ollama -> connection refused"), "x")
    assert down.kind == "providers_unavailable" and down.status == "stopped_quota"
