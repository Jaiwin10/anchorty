"""Loads the committed prompt templates in /prompts.

Templates use `${name}` placeholders (string.Template) so JSON braces in prompts need no escaping.
Every LLM call records which template produced it (name + content hash) for the audit trail.
"""

from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path
from string import Template

PROMPTS_DIR = Path(__file__).resolve().parents[3] / "prompts"


class PromptNotFoundError(FileNotFoundError):
    pass


@lru_cache(maxsize=64)
def load_prompt(name: str) -> str:
    path = PROMPTS_DIR / f"{name}.txt"
    if not path.exists():
        raise PromptNotFoundError(f"Prompt template '{name}' not found at {path}")
    return path.read_text(encoding="utf-8")


def render_prompt(name: str, **values: object) -> str:
    template = Template(load_prompt(name))
    return template.substitute({k: str(v) for k, v in values.items()})


def prompt_hash(name: str) -> str:
    return hashlib.sha256(load_prompt(name).encode("utf-8")).hexdigest()[:12]


def list_prompts() -> list[str]:
    return sorted(p.stem for p in PROMPTS_DIR.glob("*.txt"))
