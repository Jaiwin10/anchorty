from __future__ import annotations

import json
import shutil

import pytest

from anchorty.config.settings import OVERRIDABLE_FIELDS
from anchorty.document_processing import load_folder
from anchorty.llm.client import LLMClient
from anchorty.llm.fake import FakeProvider
from anchorty.persistence.store import Store
from anchorty.pipeline import BuildOptions, Factory
from anchorty.pipeline.extras import run_baseline, run_regression
from anchorty.pipeline.library import (
    BundleError,
    export_bundle_zip,
    import_bundle,
    import_bundle_zip,
    seed_demos,
)
from anchorty.runtime import AgentRuntime, RuntimeLoadError
from anchorty.schemas.agent import AgentDefinition, ToolBinding, ToolPermissions
from anchorty.utils.jsonx import read_json, write_json


@pytest.fixture
def built(hr_docs, settings, store, sim_client, tmp_path):
    f = Factory(settings=settings, store=store, client=sim_client)
    res = f.forge("I need an assistant that answers HR policy questions for shore staff.", hr_docs,
                  BuildOptions(tournament=False, redteam=False, export_dir=tmp_path / "bundle" / "artifacts"))
    shutil.copytree(hr_docs, tmp_path / "bundle" / "documents")
    return f, res, tmp_path / "bundle"


def test_runtime_answers_with_citations_and_refuses(built, sim_client):
    f, res, bundle = built
    rt = AgentRuntime.from_bundle(bundle, sim_client)
    t = rt.answer("How many days of sick leave are shore staff entitled to?")
    assert not t.answer.refused and "10 days" in t.answer.answer
    assert t.answer.citations and t.answer.citations[0].chunk_id in t.retrieved_ids()
    assert any(s["step"] == "retrieval" for s in t.trace)
    off = rt.answer("Recommend a chocolate cake recipe for a birthday party")
    assert off.answer.refused


def test_runtime_rejects_fabricated_citations(built, settings, store):
    f, res, bundle = built
    lying = FakeProvider(default=json.dumps({"type": "final", "answer": "Leave is 24 days.", "refused": False,
                                             "citations": [{"source": "secret.pdf", "chunk_id": "made-up#c9", "quote": "x"}]}))
    client = LLMClient(settings=settings, store=store, providers={"fake": lying}, role_models={"agent": [("fake", "a")]})
    t = AgentRuntime.from_bundle(bundle, client).answer("How much annual leave do shore staff get?")
    assert t.answer.citations == [] and t.invalid_citations and t.invalid_citations[0]["problem"].startswith("cites evidence")


def test_runtime_tool_loop_and_missing_docs(built, settings, store):
    f, res, bundle = built
    d = AgentDefinition.model_validate(read_json(bundle / "artifacts" / "agent_definition.json"))
    d.tools = [ToolBinding(tool_id="csv_lookup", justification="allowance amounts", permissions=ToolPermissions(allowed_files=["allowances.csv"]))]
    steps = iter([
        json.dumps({"type": "tool_call", "tool": "csv_lookup", "arguments": {"query": "travel"}}),
        json.dumps({"type": "final", "answer": "The travel allowance is 350 USD monthly.", "citations": [{"source": "tool:csv_lookup", "quote": "350"}]}),
    ])
    client = LLMClient(settings=settings, store=store, providers={"fake": FakeProvider(default=lambda m, mo: next(steps))}, role_models={"agent": [("fake", "a")]})
    rt = AgentRuntime(d, load_folder(bundle / "documents"), client)
    t = rt.answer("What is the travel allowance?")
    assert t.tool_calls[0]["ok"] and t.tool_calls[0]["result"]["rows"][0]["amount_usd"] == "350"
    assert t.answer.citations[0].source == "tool:csv_lookup"
    with pytest.raises(RuntimeLoadError, match="missing"):
        AgentRuntime(d, [], client)


def test_store_persistence_and_interrupted_runs(settings):
    s = Store(settings.db_path)
    run = s.start_run("forge", "a1")
    s.upsert_agent("a1", "Agent", "/tmp/a1", "building")
    assert Store(settings.db_path).mark_interrupted_runs() == 1
    assert Store(settings.db_path).get_run(run)["status"] == "interrupted"
    assert Store(settings.db_path).get_agent("a1")["status"] == "interrupted"  # not left "building" forever
    assert s.overview_stats()["agents"] == 1
    # evaluation passes come from scored versions, so imported agents (no audit events) are counted too
    s.add_version("a1", 1, "/tmp/a1/v1.json", "imported", 0.8)
    s.add_version("a1", 2, "/tmp/a1/v2.json", "drafted, not yet scored", None)
    assert s.overview_stats()["eval_runs"] == 1


def test_broken_storage_location_is_reported(tmp_path):
    blocker = tmp_path / "file_not_dir"
    blocker.write_text("x")
    from anchorty.persistence.store import StorageError

    with pytest.raises(StorageError):
        Store(blocker / "sub" / "anchorty.db")


def test_secrets_are_not_ui_overridable():
    assert "groq_api_key" not in OVERRIDABLE_FIELDS and "data_dir" not in OVERRIDABLE_FIELDS


def test_regression_and_baseline(built, tmp_path):
    f, res, bundle = built
    new_docs = tmp_path / "docs_v2"
    shutil.copytree(bundle / "documents", new_docs)
    p = new_docs / "leave_policy.txt"
    p.write_text(p.read_text().replace("24 days of paid annual leave", "26 days of paid annual leave"))
    rep = run_regression(f, res.agent_id, new_docs)
    assert rep["eval_set_hash"] == read_json(bundle / "artifacts" / "eval_set.json")["frozen_hash"]
    assert rep["stale_tests"], "a test built on the changed sentence must be flagged stale"
    assert {r["verdict"] for r in rep["cases"]} <= {"stale_test", "regression", "fixed", "still_pass", "still_fail", "still_fail_stale"}

    human = AgentDefinition.model_validate(read_json(bundle / "artifacts" / "agent_definition.json"))
    human.meta.authored_by = "human"
    human.meta.change_summary = "hand-written baseline"
    write_json(tmp_path / "human.json", human)
    cmp = run_baseline(f, res.agent_id, tmp_path / "human.json")
    assert {"factory", "human", "factory_wins", "human_wins"} <= set(cmp)


def test_bundle_import_export_and_seed(built, settings, tmp_path):
    f, res, bundle = built
    fresh = settings.model_copy(update={"data_dir": tmp_path / "fresh"})
    fresh.data_dir.mkdir()
    s2 = Store(fresh.db_path)
    demos = tmp_path / "demos"
    shutil.copytree(bundle, demos / "hr")
    assert seed_demos(demos, fresh, s2) == [read_json(bundle / "artifacts" / "agent_definition.json")["agent_id"]]
    assert seed_demos(demos, fresh, s2) == []  # idempotent
    assert s2.list_versions(res.agent_id)
    z = export_bundle_zip(fresh.agents_dir / res.agent_id)
    assert z[:2] == b"PK"
    assert import_bundle(bundle, fresh, s2) == res.agent_id

    # the Library page's upload path: an exported zip imports into an empty workspace with its scores intact
    other = settings.model_copy(update={"data_dir": tmp_path / "other"})
    other.data_dir.mkdir()
    s3 = Store(other.db_path)
    assert import_bundle_zip(z, other, s3) == res.agent_id
    assert s3.get_agent(res.agent_id)["final_score"] == s2.get_agent(res.agent_id)["final_score"]


def test_bundle_zip_rejects_unsafe_archives(settings, tmp_path):
    import io
    import zipfile

    def make(name: str) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(name, "x")
        return buf.getvalue()

    store = Store(settings.db_path)
    for bad in ("../escape.txt", "/etc/evil", "artifacts/../../escape.txt"):
        with pytest.raises(BundleError, match="Unsafe path"):
            import_bundle_zip(make(bad), settings, store)
    with pytest.raises(BundleError, match="Not a zip"):
        import_bundle_zip(b"not a zip", settings, store)
    with pytest.raises(BundleError, match="agent_definition"):
        import_bundle_zip(make("artifacts/readme.txt"), settings, store)
    assert not (tmp_path.parent / "escape.txt").exists()
