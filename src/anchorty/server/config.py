"""Settings of the hosted service. All from the environment; the engine's own settings stay in anchorty.config."""

from __future__ import annotations

import base64
import hashlib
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
    visitor_header: str = Field("", description="Header with the visitor's address, for a platform that overwrites whatever visitors send in it")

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
    "ANCHORTY_VISITOR_HEADER": "visitor_header",
    "ANCHORTY_FREE_BUILDS_PER_DAY": "free_builds_per_day",
    "ANCHORTY_FREE_CHATS_PER_DAY": "free_chats_per_day",
    "ANCHORTY_BUILD_SLOTS": "build_slots",
}


def load_server_settings(data_dir: Path) -> ServerSettings:
    values = {field: os.environ[env] for env, field in _ENV.items() if os.environ.get(env)}
    if os.environ.get("RAILWAY_ENVIRONMENT_ID"):
        _on_railway(values, data_dir)
    url = values.setdefault("public_url", "http://localhost:8000").rstrip("/")
    values["public_url"] = url
    local = urlparse(url).hostname in ("localhost", "127.0.0.1")
    if not local and not url.startswith("https://"):
        raise RuntimeError("ANCHORTY_PUBLIC_URL must start with https:// — sign-in cookies and API keys travel over it.")
    key = os.environ.get("ANCHORTY_SECRET_KEY", "")
    if not key:
        if not local:
            raise RuntimeError("ANCHORTY_SECRET_KEY is not set. Use at least 32 random characters, for example from a password manager, and keep a copy.")
        key = _local_key(data_dir)
    return ServerSettings(secret_key=SecretStr(_as_fernet_key(key)), **values)


def _on_railway(values: dict[str, str], data_dir: Path) -> None:
    """Railway knows the address and overwrites X-Real-IP on every request, so neither has to be typed in. What is missing is said plainly."""
    if domain := os.environ.get("RAILWAY_PUBLIC_DOMAIN"):
        values.setdefault("public_url", f"https://{domain}")
    if "public_url" not in values:
        raise RuntimeError("This service has no web address yet. In Railway, open Settings, then Networking, generate a domain and deploy again.")
    values.setdefault("visitor_header", "X-Real-IP")
    disk = os.environ.get("RAILWAY_VOLUME_MOUNT_PATH")
    if not disk or not data_dir.resolve().is_relative_to(Path(disk).resolve()):
        raise RuntimeError(f"There is no volume, so the next update would delete everything. In Railway, add a volume with the mount path {data_dir} and deploy again.")


def _as_fernet_key(secret: str) -> str:
    """A key from `anchorty secret-key` is used as it is. Any other long random text works too, for people without a command line."""
    try:
        Fernet(secret.encode())
        return secret
    except ValueError:
        pass
    if len(secret) < 32:
        raise RuntimeError("ANCHORTY_SECRET_KEY is too short. Use at least 32 random characters, for example from a password manager.")
    return base64.urlsafe_b64encode(hashlib.scrypt(secret.encode(), salt=b"anchorty", n=2**14, r=8, p=1, dklen=32)).decode()


def _local_key(data_dir: Path) -> str:
    """Development only: a generated key next to the database. In production it must not live beside what it protects."""
    path = data_dir / "dev-secret.key"
    if not path.exists():
        data_dir.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(Fernet.generate_key().decode())
    return path.read_text().strip()
