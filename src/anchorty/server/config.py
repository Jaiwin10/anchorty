"""Settings of the hosted service. All from the environment; the engine's own settings stay in anchorty.config."""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlparse

from cryptography.fernet import Fernet
from pydantic import BaseModel, Field, SecretStr

HOSTED_PROVIDERS = ("groq", "gemini", "openai", "openrouter")
MB = 1024 * 1024


class ServerSettings(BaseModel):
    public_url: str = "http://localhost:8000"
    secret_key: SecretStr
    google_client_id: str = ""
    google_client_secret: SecretStr = SecretStr("")
    operator_name: str = ""  # shown to everyone on the privacy and terms pages
    operator_contact: str = ""
    trusted_proxies: int = Field(0, ge=0, le=5, description="Reverse proxies in front of the app; decides which X-Forwarded-For entry is the visitor")

    free_builds_per_day: int = Field(0, ge=0)  # paid with the site's own key: nothing is spent until the owner raises this
    free_chats_per_day: int = Field(0, ge=0)  # per person, with the site's key: chats with example agents and with free-built ones
    build_slots: int = Field(2, ge=1, le=16)
    short_slots: int = Field(2, ge=1, le=8)

    max_file_bytes: int = 25 * MB
    max_files: int = 20
    max_agent_bytes: int = 100 * MB
    max_agents: int = 50
    max_guest_agents: int = 3
    guest_hours: int = 24
    session_days: int = 30
    chats_per_minute: int = 20
    guests_per_hour: int = 20  # new guest sessions from one address

    @property
    def secure(self) -> bool:
        return self.public_url.startswith("https://")

    @property
    def google_enabled(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret.get_secret_value())


_ENV = {
    "ANCHORTY_PUBLIC_URL": "public_url",
    "ANCHORTY_OPERATOR_NAME": "operator_name",
    "ANCHORTY_OPERATOR_CONTACT": "operator_contact",
    "GOOGLE_CLIENT_ID": "google_client_id",
    "GOOGLE_CLIENT_SECRET": "google_client_secret",
    "ANCHORTY_TRUSTED_PROXIES": "trusted_proxies",
    "ANCHORTY_FREE_BUILDS_PER_DAY": "free_builds_per_day",
    "ANCHORTY_FREE_CHATS_PER_DAY": "free_chats_per_day",
    "ANCHORTY_BUILD_SLOTS": "build_slots",
}


def load_server_settings(data_dir: Path) -> ServerSettings:
    values = {field: os.environ[env] for env, field in _ENV.items() if os.environ.get(env)}
    url = values.setdefault("public_url", "http://localhost:8000").rstrip("/")
    values["public_url"] = url
    local = urlparse(url).hostname in ("localhost", "127.0.0.1")
    if not local and not url.startswith("https://"):
        raise RuntimeError("ANCHORTY_PUBLIC_URL must start with https:// — sign-in cookies and API keys travel over it.")
    key = os.environ.get("ANCHORTY_SECRET_KEY", "")
    if not key:
        if not local:
            raise RuntimeError("ANCHORTY_SECRET_KEY is not set. Create one with: anchorty secret-key")
        key = _local_key(data_dir)
    Fernet(key.encode())  # fails here, with a clear traceback, rather than on the first saved key
    return ServerSettings(secret_key=SecretStr(key), **values)


def _local_key(data_dir: Path) -> str:
    """Development only: a generated key next to the database. In production it must not live beside what it protects."""
    path = data_dir / "dev-secret.key"
    if not path.exists():
        data_dir.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(Fernet.generate_key().decode())
    return path.read_text().strip()
