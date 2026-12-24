"""Tool registry: binds registry/tools_registry.json metadata to implementations and enforces permissions."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field

from anchorty.schemas.agent import ToolBinding
from anchorty.tools.base import Tool, ToolContext, ToolError
from anchorty.tools.builtin import CalculatorTool, CsvLookupTool, CurrentDateTool, WeatherTool

REGISTRY_PATH = Path(__file__).resolve().parents[3] / "registry" / "tools_registry.json"

_IMPLEMENTATIONS: dict[str, type[Tool]] = {
    "csv_lookup": CsvLookupTool,
    "calculator": CalculatorTool,
    "weather": WeatherTool,
    "current_date": CurrentDateTool,
}


class ToolSpec(BaseModel):
    id: str
    name: str
    description: str
    when_to_use: str
    requires_csv_knowledge: bool = False
    network: bool = False
    network_hosts: list[str] = Field(default_factory=list)
    selection_signals: list[str] = Field(default_factory=list)
    input_schema_doc: dict = Field(default_factory=dict)
    output_schema_doc: dict = Field(default_factory=dict)

    def input_json_schema(self) -> dict:
        return _IMPLEMENTATIONS[self.id].Input.model_json_schema()

    def output_json_schema(self) -> dict:
        return _IMPLEMENTATIONS[self.id].Output.model_json_schema()


class RegistryError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def load_registry(path: str | None = None) -> dict[str, ToolSpec]:
    p = Path(path) if path else REGISTRY_PATH
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RegistryError(f"Tool registry unreadable at {p}: {exc}") from exc
    specs = {t["id"]: ToolSpec(**t) for t in raw.get("tools", [])}
    missing_impl = set(specs) - set(_IMPLEMENTATIONS)
    if missing_impl:
        raise RegistryError(f"Registry lists tools with no implementation: {sorted(missing_impl)}")
    return specs


def get_tool(tool_id: str) -> Tool:
    if tool_id not in load_registry():
        raise ToolError(f"Tool '{tool_id}' is not registered")
    return _IMPLEMENTATIONS[tool_id]()


def default_permissions(spec: ToolSpec, csv_files: list[str]) -> dict:
    return {
        "allowed_files": list(csv_files) if spec.requires_csv_knowledge else [],
        "network_hosts": list(spec.network_hosts) if spec.network else [],
        "max_calls_per_turn": 3,
    }


class ToolExecutor:
    """Executes tool calls for one agent, allowing only the tools bound in its definition."""

    def __init__(self, bindings: list[ToolBinding], ctx: ToolContext, overrides: dict[str, Tool] | None = None):
        self._bindings = {b.tool_id: b for b in bindings}
        self._ctx = ctx
        self._overrides = overrides or {}
        self._calls_this_turn: dict[str, int] = {}

    @property
    def tool_ids(self) -> list[str]:
        return list(self._bindings)

    def for_turn(self) -> ToolExecutor:
        """A fresh executor with its own call limits, so answers given in parallel cannot use up each other's calls."""
        return ToolExecutor(list(self._bindings.values()), self._ctx, self._overrides)

    def call(self, tool_id: str, args: dict) -> dict:
        binding = self._bindings.get(tool_id)
        if binding is None:
            raise ToolError(f"Tool '{tool_id}' is not attached to this agent. Available: {self.tool_ids or 'none'}")
        n = self._calls_this_turn.get(tool_id, 0)
        if n >= binding.permissions.max_calls_per_turn:
            raise ToolError(f"Tool '{tool_id}' call limit ({binding.permissions.max_calls_per_turn}) reached for this turn")
        self._calls_this_turn[tool_id] = n + 1
        ctx = ToolContext(
            csv_documents=self._ctx.csv_documents,
            allowed_files=binding.permissions.allowed_files,
            network_hosts=binding.permissions.network_hosts,
            offline=self._ctx.offline,
        )
        tool = self._overrides.get(tool_id) or get_tool(tool_id)
        return tool.execute(args, ctx)
