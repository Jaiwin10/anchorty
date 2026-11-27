"""Tool contracts. Tools are the only way a generated agent can act beyond text; each one is
schema-validated in and out, permission-checked and never able to run arbitrary code."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, ClassVar

from pydantic import BaseModel

from anchorty.document_processing.loaders import LoadedDocument


class ToolError(RuntimeError):
    """Raised for invalid input, permission violations or upstream failures. The message is shown to the agent."""


@dataclass
class ToolContext:
    """What a tool may touch for one agent: its own CSV documents and an allow-list of network hosts."""

    csv_documents: dict[str, LoadedDocument] = field(default_factory=dict)
    allowed_files: list[str] = field(default_factory=list)
    network_hosts: list[str] = field(default_factory=list)
    offline: bool = False


class Tool:
    id: ClassVar[str]
    Input: ClassVar[type[BaseModel]]
    Output: ClassVar[type[BaseModel]]

    def run(self, data: BaseModel, ctx: ToolContext) -> BaseModel:  # pragma: no cover - interface
        raise NotImplementedError

    def execute(self, raw_args: dict[str, Any], ctx: ToolContext) -> dict:
        try:
            data = self.Input.model_validate(raw_args or {})
        except Exception as exc:
            raise ToolError(f"Invalid arguments for {self.id}: {exc}") from exc
        out = self.run(data, ctx)
        return self.Output.model_validate(out.model_dump()).model_dump()
