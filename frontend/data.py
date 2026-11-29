"""Read-side view of an agent's artifacts for the UI. Pages ask for data here instead of opening files themselves.

Every JSON read is cached on (path, modification time), so a page rerun does not re-parse unchanged artifacts while a
finished run's new files are picked up immediately. Nothing here writes.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import streamlit as st

from anchorty.schemas.evals import EvalRun, EvalSet
from anchorty.undertow.graph import KnowledgeGraph


@st.cache_data(show_spinner=False, max_entries=512)
def _read_json(path: str, mtime: float) -> dict | list | None:  # noqa: ARG001 - mtime is the cache key
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def read_json(path: Path) -> dict | list | None:
    try:
        return _read_json(str(path), path.stat().st_mtime)
    except OSError:
        return None


@dataclass
class Artifacts:
    agent: dict

    @property
    def root(self) -> Path:
        return Path(self.agent["root_dir"])

    @property
    def art(self) -> Path:
        return self.root / "artifacts"

    def json(self, *parts: str) -> dict | list | None:
        return read_json(self.art.joinpath(*parts))

    def exists(self, *parts: str) -> bool:
        return self.art.joinpath(*parts).exists()

    # ------------------------------------------------------------------ typed views
    @cached_property
    def scorecard(self) -> dict:
        return self.json("scorecard.json") or {}

    @cached_property
    def eval_set(self) -> EvalSet | None:
        raw = self.json("eval_set.json")
        return EvalSet.model_validate(raw) if raw else None

    @cached_property
    def runs(self) -> dict[int, EvalRun]:
        out: dict[int, EvalRun] = {}
        for p in sorted((self.art / "eval_results").glob("iteration_*.json")):
            raw = read_json(p)
            if raw:
                r = EvalRun.model_validate(raw)
                out[r.iteration] = r
        return out

    @cached_property
    def graph(self) -> KnowledgeGraph | None:
        raw = self.json("undertow", "knowledge_graph.json")
        return KnowledgeGraph.model_validate(raw) if raw else None

    @property
    def iteration_log(self) -> dict | None:
        return self.json("iteration_log.json")

    @property
    def predictions(self) -> dict:
        return self.json("undertow", "predictions.json") or {}

    @property
    def prediction_scoring(self) -> dict:
        return self.json("undertow", "prediction_scoring.json") or {}

    @property
    def redteam(self) -> dict | None:
        return self.json("undertow", "redteam.json")

    @property
    def ablation(self) -> dict | None:
        return self.json("undertow", "ablation.json")

    @property
    def grounding(self) -> dict | None:
        return self.json("grounding_report.json")

    @property
    def requirements(self) -> dict | None:
        return self.json("requirements.json")

    @property
    def definition(self) -> dict | None:
        return self.json("agent_definition.json")

    @property
    def generation_report(self) -> dict:
        return self.json("generation_report.json") or {}

    @property
    def halt(self) -> dict | None:
        return self.json("run_halt.json")

    @property
    def tournament(self) -> dict | None:
        return self.json("tournament.json")

    @property
    def baseline(self) -> dict | None:
        return self.json("baseline", "baseline_comparison.json")

    @property
    def regressions(self) -> list[dict]:
        return [r for p in sorted((self.art / "regression").glob("regression_*.json"), reverse=True) if (r := read_json(p))]

    @property
    def documents(self) -> list[dict]:
        return self.json("documents_manifest.json") or []

    @property
    def report_md(self) -> str | None:
        p = self.art / "quality_report.md"
        return p.read_text(encoding="utf-8") if p.exists() else None

    def files(self) -> list[Path]:
        return sorted(p for p in self.art.rglob("*") if p.is_file()) if self.art.exists() else []
