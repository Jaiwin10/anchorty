"""Application settings.

Resolution order (later wins):
  1. Defaults in this file
  2. Environment variables / `.env` (python-dotenv) / Streamlit secrets (injected into env by app.py)
  3. Non-secret UI overrides persisted in `<data_dir>/settings.json`

Secrets (API keys) are only ever read from the environment and are never written to disk.
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field, SecretStr, field_validator

PROJECT_ROOT = Path(__file__).resolve().parents[3]

ProviderName = Literal["groq", "gemini", "openai", "openrouter", "ollama"]

# Fields the UI may change and persist. Anything not listed here (notably secrets) is env-only.
OVERRIDABLE_FIELDS = {
    "llm_provider",
    "fallback_provider",
    "generator_model",
    "agent_model",
    "judge_model",
    "openai_model",
    "openai_judge_model",
    "openrouter_model",
    "openrouter_judge_model",
    "gemini_model",
    "gemini_judge_model",
    "gemini_rpm",
    "gemini_tpm",
    "ollama_model",
    "ollama_judge_model",
    "vector_backend",
    "embedder",
    "default_chunk_size",
    "default_chunk_overlap",
    "default_top_k",
    "max_iterations",
    "pass_threshold",
    "min_eval_cases",
    "eval_concurrency",
    "run_token_budget",
    "llm_cache",
    "groq_rpm",
    "groq_tpm",
    "enable_tournament",
    "enable_redteam",
    "min_iteration_gain",
}


class Settings(BaseModel):
    data_dir: Path = PROJECT_ROOT / "data"

    llm_provider: ProviderName = "groq"
    fallback_provider: Literal["ollama", "none"] = "ollama"

    groq_api_key: SecretStr | None = None
    groq_base_url: str = "https://api.groq.com/openai/v1"
    generator_model: str = "openai/gpt-oss-20b"
    agent_model: str = "openai/gpt-oss-120b"  # own model = own daily quota; the agent uses ~65% of a build's tokens
    judge_model: str = "qwen/qwen3.8-27b"
    agent_model_override: str = ""  # answers instead of the provider's usual agent model; everything else stays
    groq_rpm: int = Field(30, ge=1, le=10000)
    groq_tpm: int = Field(8000, ge=500, le=10_000_000)

    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    # Same family as the agent, which the report points out. Gemma would be independent but is often overloaded.
    gemini_judge_model: str = "gemini-3.8-flash"
    gemini_rpm: int = Field(15, ge=1, le=10000)
    gemini_tpm: int = Field(250_000, ge=500, le=10_000_000)

    openai_api_key: SecretStr | None = None
    openai_model: str = "gpt-5-mini"
    openai_judge_model: str = "gpt-5-mini"
    openrouter_api_key: SecretStr | None = None
    openrouter_model: str = "openai/gpt-oss-120b"
    openrouter_judge_model: str = "qwen/qwen3-32b"
    paid_rpm: int = Field(300, ge=1, le=10000)  # OpenAI and OpenRouter; their own limits still answer with 429
    paid_tpm: int = Field(200_000, ge=500, le=10_000_000)

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3:8b"
    ollama_judge_model: str = "qwen3:8b"

    vector_backend: Literal["chroma", "numpy"] = "chroma"
    embedder: Literal["onnx-minilm", "hashing"] = "onnx-minilm"

    default_chunk_size: int = Field(900, ge=200, le=4000)
    default_chunk_overlap: int = Field(150, ge=0, le=1000)
    default_top_k: int = Field(5, ge=1, le=20)

    max_iterations: int = Field(3, ge=0, le=3)  # later repairs rarely pay for a full test pass
    pass_threshold: float = Field(0.85, ge=0.0, le=1.0)
    min_eval_cases: int = Field(24, ge=20, le=80)
    eval_concurrency: int = Field(4, ge=1, le=32)  # questions in flight at once; the rate limiter still applies
    run_token_budget: int = Field(400_000, ge=10_000)
    min_iteration_gain: float = Field(0.02, ge=0.0, le=0.5)
    llm_cache: bool = True
    enable_tournament: bool = False  # costliest stage; rarely changes the winner at this eval size (demos/README.md)
    enable_redteam: bool = True

    request_timeout_s: float = 120.0

    @field_validator("default_chunk_overlap")
    @classmethod
    def _overlap_lt_size(cls, v: int, info):  # noqa: ANN001
        size = info.data.get("default_chunk_size", 900)
        if v >= size:
            raise ValueError("chunk overlap must be smaller than chunk size")
        return v

    # ---- derived paths ---------------------------------------------------
    @property
    def db_path(self) -> Path:
        return self.data_dir / "anchorty.db"

    @property
    def agents_dir(self) -> Path:
        return self.data_dir / "agents"

    @property
    def overrides_path(self) -> Path:
        return self.data_dir / "settings.json"

    def has_groq_key(self) -> bool:
        return bool(self.groq_api_key and self.groq_api_key.get_secret_value().strip())

    def public_dict(self) -> dict:
        """Settings safe to display or export (secrets masked)."""
        d = self.model_dump(mode="json")
        d["groq_api_key"] = "configured" if self.has_groq_key() else "not set"
        for k in ("gemini_api_key", "openai_api_key", "openrouter_api_key"):
            d[k] = "configured" if getattr(self, k) else "not set"
        return d


_ENV_MAP = {
    "ANCHORTY_DATA_DIR": "data_dir",
    "ANCHORTY_LLM_PROVIDER": "llm_provider",
    "ANCHORTY_FALLBACK_PROVIDER": "fallback_provider",
    "GROQ_API_KEY": "groq_api_key",
    "GROQ_BASE_URL": "groq_base_url",
    "ANCHORTY_GENERATOR_MODEL": "generator_model",
    "ANCHORTY_AGENT_MODEL": "agent_model",
    "ANCHORTY_JUDGE_MODEL": "judge_model",
    "ANCHORTY_GROQ_RPM": "groq_rpm",
    "ANCHORTY_GROQ_TPM": "groq_tpm",
    "GEMINI_API_KEY": "gemini_api_key",
    "ANCHORTY_GEMINI_MODEL": "gemini_model",
    "ANCHORTY_GEMINI_JUDGE_MODEL": "gemini_judge_model",
    "ANCHORTY_GEMINI_RPM": "gemini_rpm",
    "ANCHORTY_GEMINI_TPM": "gemini_tpm",
    "OPENAI_API_KEY": "openai_api_key",
    "ANCHORTY_OPENAI_MODEL": "openai_model",
    "ANCHORTY_OPENAI_JUDGE_MODEL": "openai_judge_model",
    "OPENROUTER_API_KEY": "openrouter_api_key",
    "ANCHORTY_OPENROUTER_MODEL": "openrouter_model",
    "ANCHORTY_OPENROUTER_JUDGE_MODEL": "openrouter_judge_model",
    "OLLAMA_BASE_URL": "ollama_base_url",
    "ANCHORTY_OLLAMA_MODEL": "ollama_model",
    "ANCHORTY_OLLAMA_JUDGE_MODEL": "ollama_judge_model",
    "ANCHORTY_VECTOR_BACKEND": "vector_backend",
    "ANCHORTY_EMBEDDER": "embedder",
    "ANCHORTY_MAX_ITERATIONS": "max_iterations",
    "ANCHORTY_PASS_THRESHOLD": "pass_threshold",
    "ANCHORTY_MIN_EVAL_CASES": "min_eval_cases",
    "ANCHORTY_EVAL_CONCURRENCY": "eval_concurrency",
    "ANCHORTY_RUN_TOKEN_BUDGET": "run_token_budget",
    "ANCHORTY_LLM_CACHE": "llm_cache",
    "ANCHORTY_ENABLE_TOURNAMENT": "enable_tournament",
    "ANCHORTY_ENABLE_REDTEAM": "enable_redteam",
}


def _from_env() -> dict:
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    values: dict = {}
    for env_key, field in _ENV_MAP.items():
        raw = os.getenv(env_key)
        if raw is None or raw == "":
            continue
        values[field] = raw
    if "data_dir" in values:
        p = Path(values["data_dir"]).expanduser()
        values["data_dir"] = p if p.is_absolute() else PROJECT_ROOT / p
    return values


def _load_overrides(data_dir: Path) -> dict:
    path = data_dir / "settings.json"
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Settings override file {path} is unreadable: {exc}") from exc
    return {k: v for k, v in raw.items() if k in OVERRIDABLE_FIELDS}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    base = _from_env()
    data_dir = Path(base.get("data_dir", PROJECT_ROOT / "data"))
    merged = {**base, **_load_overrides(data_dir)}
    settings = Settings(**merged)
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return settings


def reset_settings_cache() -> None:
    get_settings.cache_clear()


def save_overrides(changes: dict) -> Settings:
    """Validate and persist non-secret overrides; returns the new effective settings."""
    illegal = set(changes) - OVERRIDABLE_FIELDS
    if illegal:
        raise ValueError(f"These settings cannot be changed from the UI: {sorted(illegal)}")
    current = get_settings()
    candidate = Settings(**{**current.model_dump(), **changes})  # raises ValidationError if invalid
    existing = _load_overrides(current.data_dir)
    existing.update(changes)
    current.overrides_path.write_text(json.dumps(existing, indent=2), encoding="utf-8")
    reset_settings_cache()
    del candidate
    return get_settings()
