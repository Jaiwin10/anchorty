"""Settings on a hosting platform: what is known is filled in, what is missing is said, and visitors are told apart."""

from __future__ import annotations

import shutil
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr
from test_api import _code, app, browser  # noqa: F401 - fixtures

from anchorty.server import files
from anchorty.server.app import create_app
from anchorty.server.config import ServerSettings, load_server_settings
from anchorty.server.limits import visitor_address

WORDS = "correct horse battery staple, and some more of it"


@pytest.fixture
def railway(monkeypatch, tmp_path):  # noqa: ANN001, ANN201
    for name in ("ANCHORTY_PUBLIC_URL", "ANCHORTY_SECRET_KEY", "ANCHORTY_VISITOR_HEADER", "ANCHORTY_TRUSTED_PROXIES"):
        monkeypatch.delenv(name, raising=False)
    for name, value in {"RAILWAY_ENVIRONMENT_ID": "e", "RAILWAY_PUBLIC_DOMAIN": "anchorty.up.railway.app", "RAILWAY_VOLUME_MOUNT_PATH": str(tmp_path), "ANCHORTY_SECRET_KEY": WORDS}.items():
        monkeypatch.setenv(name, value)
    return tmp_path


def test_on_railway_only_the_secret_has_to_be_set(railway):
    cfg = load_server_settings(railway / "data")
    assert (cfg.public_url, cfg.visitor_header, cfg.secure) == ("https://anchorty.up.railway.app", "X-Real-IP", True)


def test_an_own_domain_wins(railway, monkeypatch):
    monkeypatch.setenv("ANCHORTY_PUBLIC_URL", "https://anchorty.example/")
    assert load_server_settings(railway).public_url == "https://anchorty.example"


@pytest.mark.parametrize(("missing", "says"), [("RAILWAY_PUBLIC_DOMAIN", "generate a domain"), ("RAILWAY_VOLUME_MOUNT_PATH", "add a volume"), ("ANCHORTY_SECRET_KEY", "ANCHORTY_SECRET_KEY is not set")])
def test_what_is_missing_on_railway_is_said(railway, monkeypatch, missing, says):
    monkeypatch.delenv(missing)
    with pytest.raises(RuntimeError, match=says):
        load_server_settings(railway)


def test_a_volume_somewhere_else_does_not_count(railway, monkeypatch, tmp_path):
    monkeypatch.setenv("RAILWAY_VOLUME_MOUNT_PATH", str(tmp_path / "other"))
    with pytest.raises(RuntimeError, match="add a volume"):
        load_server_settings(railway / "data")


def test_any_long_text_can_be_the_secret(monkeypatch, tmp_path):
    def key(text: str) -> str:
        monkeypatch.setenv("ANCHORTY_SECRET_KEY", text)
        return load_server_settings(tmp_path).secret_key.get_secret_value()

    ready = Fernet.generate_key().decode()
    assert key(ready) == ready  # sites that already run keep their key
    assert key(WORDS) == key(WORDS) != key(WORDS + "!")
    box = Fernet(key(WORDS).encode())
    assert box.decrypt(box.encrypt(b"x")) == b"x"
    with pytest.raises(RuntimeError, match="too short"):
        key("password")


def test_who_is_asking():
    def seen(headers: dict[str, str], **cfg: object) -> str:
        request = SimpleNamespace(headers={k.lower(): v for k, v in headers.items()}, client=SimpleNamespace(host="10.0.0.1"))
        request.headers = type("H", (dict,), {"get": lambda self, k, d=None: dict.get(self, k.lower(), d)})(request.headers)
        return visitor_address(request, ServerSettings(secret_key=SecretStr("x"), **cfg))

    sent = {"X-Real-IP": "203.0.113.7", "X-Forwarded-For": "203.0.113.7, 100.64.0.2"}
    assert seen(sent, visitor_header="X-Real-IP") == "203.0.113.7"
    assert seen({"X-Forwarded-For": "1.1.1.1, 203.0.113.7"}, visitor_header="X-Real-IP", trusted_proxies=1) == "203.0.113.7"
    assert seen(sent) == "10.0.0.1"  # nobody vouches for these headers, and anyone can send them
    assert seen({}, visitor_header="X-Real-IP") == "10.0.0.1"


def test_visitors_behind_a_platform_do_not_share_one_limit(service):
    service.config.visitor_header = "X-Real-IP"
    service.config.guests_per_hour = 2
    site = create_app(service)
    ask = {"brief": "An assistant that answers questions about our leave policy.", "pay_with": "groq"}

    def new_guest(address: str) -> int:
        return TestClient(site).post("/api/v1/agents", json=ask, headers={"X-Real-IP": address}).status_code

    assert [new_guest("203.0.113.7") for _ in range(3)] == [201, 201, 429]
    assert new_guest("203.0.113.8") == 201


def test_uploads_end_before_the_disk_is_full(browser, monkeypatch):  # noqa: F811
    c, mb = browser(), 1024**2
    url = f"/api/v1/agents/{c.post('/api/v1/agents', json={'brief': 'An assistant that answers questions about our leave policy.', 'pay_with': 'groq'}).json()['id']}"

    def upload(total: int, free: int) -> tuple[int, str] | int:
        monkeypatch.setattr(files.shutil, "disk_usage", lambda _p: shutil._ntuple_diskusage(total * mb, (total - free) * mb, free * mb))
        r = c.post(f"{url}/files", files={"file": ("leave.txt", b"Annual leave is 24 days for all staff.")})
        return r.status_code if r.status_code == 201 else _code(r)

    assert upload(500, 60) == 201  # a small disk keeps a tenth
    assert upload(500, 40) == (507, "storage_full")
    assert upload(100_000, 600) == 201  # a large one keeps 500 MB
    assert upload(100_000, 400) == (507, "storage_full")


def test_the_platform_chooses_the_port(monkeypatch):
    from anchorty import cli
    from anchorty.server import run

    seen: list[int] = []
    monkeypatch.setattr(run, "serve", lambda _host, port, with_worker: seen.append(port) or 0)
    monkeypatch.setenv("PORT", "9123")
    cli.main(["serve"])
    monkeypatch.delenv("PORT")
    cli.main(["serve"])
    cli.main(["serve", "--port", "8001"])
    assert seen == [9123, 8000, 8001]
