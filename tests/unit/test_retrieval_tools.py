from __future__ import annotations

from datetime import datetime

import httpx
import pytest

from anchorty.document_processing import load_bytes
from anchorty.retrieval import KnowledgeIndex, Retriever
from anchorty.schemas.agent import (
    ChunkingConfig,
    EmbeddingConfig,
    RetrievalConfig,
    ToolBinding,
    ToolPermissions,
)
from anchorty.tools import ToolContext, ToolError, ToolExecutor, load_registry
from anchorty.tools.builtin import CalculatorTool, CsvLookupTool, CurrentDateTool, WeatherTool, safe_eval

DOCS = [
    load_bytes("leave.txt", b"ANNUAL LEAVE\n\nShore staff receive 24 days of annual leave.\n\nSICK LEAVE\n\nSick leave is 10 days per year."),
    load_bytes("parts.csv", b"part_number,name,price_usd,supplier\nPN-4471,Fuel injector nozzle,420,Nordic Marine\nPN-2210,Bilge pump impeller,85,Atlas\n"),
]


@pytest.mark.parametrize("backend", ["numpy", "chroma"])
def test_index_build_query_reload(tmp_path, backend):
    emb = EmbeddingConfig(embedder="hashing", backend=backend)
    idx = KnowledgeIndex.build(DOCS, ChunkingConfig(chunk_size=200, chunk_overlap=20), emb, tmp_path)
    assert idx.store.backend == backend and idx.store.count() == len(idx.chunks)
    r = Retriever(idx)
    res = r.search("PN-2210 price", RetrievalConfig(top_k=2, mode="hybrid", min_score=0.0))
    assert res.hits[0].chunk.text.find("PN-2210") >= 0
    assert res.diagnostics["returned"] == len(res.hits) and "latency_ms" in res.diagnostics
    again = KnowledgeIndex.load_or_build(DOCS, ChunkingConfig(chunk_size=200, chunk_overlap=20), emb, tmp_path)
    assert again.fingerprint == idx.fingerprint and len(again.chunks) == len(idx.chunks)


def test_threshold_filters_and_rank_of():
    idx = KnowledgeIndex.build(DOCS, ChunkingConfig(chunk_size=200, chunk_overlap=20), EmbeddingConfig(embedder="hashing", backend="numpy"), None)
    r = Retriever(idx)
    none = r.search("football world cup winners", RetrievalConfig(top_k=3, mode="vector", min_score=0.9))
    assert none.hits == [] and none.diagnostics["filtered_below_threshold"] >= 1
    target = next(c.chunk_id for c in idx.chunks if "PN-4471" in c.text)
    assert r.rank_of("fuel injector nozzle", [target], RetrievalConfig())[target] == 1


def test_calculator_is_safe():
    assert safe_eval("round(420*3*1.1, 2)") == 1386.0
    t = CalculatorTool()
    assert t.execute({"expression": "2^10"}, ToolContext())["result"] == 1024
    for bad in ("__import__('os')", "open('x')", "9**999999", "1/0"):
        with pytest.raises(ToolError):
            t.execute({"expression": bad}, ToolContext())


def test_csv_lookup_filters_and_permissions():
    csv = {"parts.csv": DOCS[1]}
    t = CsvLookupTool()
    out = t.execute({"filters": {"supplier": "nordic"}}, ToolContext(csv_documents=csv, allowed_files=["parts.csv"]))
    assert out["total_matches"] == 1 and out["rows"][0]["part_number"] == "PN-4471"
    out = t.execute({"query": "impeller", "columns": ["price_usd"]}, ToolContext(csv_documents=csv))
    assert out["rows"] == [{"price_usd": "85"}]
    with pytest.raises(ToolError):
        t.execute({"filters": {"colour": "red"}}, ToolContext(csv_documents=csv))
    with pytest.raises(ToolError):
        t.execute({"query": "x"}, ToolContext(csv_documents=csv, allowed_files=["other.csv"]))


def test_current_date_and_timezone():
    t = CurrentDateTool(now_fn=lambda tz: datetime(2026, 11, 27, 10, tzinfo=tz))
    assert t.execute({"timezone": "Asia/Kolkata"}, ToolContext()) == {"date": "2026-11-27", "weekday": "Friday", "iso_week": 48, "timezone": "Asia/Kolkata"}
    with pytest.raises(ToolError):
        t.execute({"timezone": "Mars/Base"}, ToolContext())


def test_weather_network_permission_and_mock():
    def handler(req: httpx.Request) -> httpx.Response:
        if "geocoding" in req.url.host:
            return httpx.Response(200, json={"results": [{"name": "Rotterdam", "country": "NL", "latitude": 51.9, "longitude": 4.5}]})
        return httpx.Response(200, json={"current": {"temperature_2m": 9.5, "wind_speed_10m": 20, "weather_code": 3, "time": "t"},
                                         "daily": {"time": ["d1"], "temperature_2m_max": [11], "temperature_2m_min": [6], "precipitation_sum": [0.2]}})

    t = WeatherTool(transport=httpx.MockTransport(handler))
    with pytest.raises(ToolError, match="not permitted"):
        t.execute({"location": "Rotterdam"}, ToolContext())
    hosts = load_registry()["weather"].network_hosts
    out = t.execute({"location": "Rotterdam"}, ToolContext(network_hosts=hosts))
    assert out["location"] == "Rotterdam, NL" and out["current"]["conditions"] == "overcast"
    with pytest.raises(ToolError):
        t.execute({"location": "Rotterdam"}, ToolContext(network_hosts=hosts, offline=True))


def test_executor_enforces_bindings_and_call_limits():
    ex = ToolExecutor([ToolBinding(tool_id="calculator", justification="totals needed", permissions=ToolPermissions(max_calls_per_turn=1))], ToolContext())
    assert ex.call("calculator", {"expression": "1+1"})["result"] == 2
    with pytest.raises(ToolError, match="limit"):
        ex.call("calculator", {"expression": "1+1"})
    with pytest.raises(ToolError, match="not attached"):
        ex.call("weather", {"location": "Oslo"})


def test_registry_is_consistent():
    reg = load_registry()
    assert set(reg) == {"csv_lookup", "calculator", "weather", "current_date"}
    for spec in reg.values():
        assert spec.input_json_schema() and spec.output_json_schema() and spec.selection_signals


def test_installed_tokenizers_still_has_what_the_embedder_calls():
    # the offline suite uses the hashing embedder, so an incompatible release would otherwise only show in production
    from tokenizers import Tokenizer

    assert hasattr(Tokenizer, "enable_truncation") and hasattr(Tokenizer, "enable_padding")
