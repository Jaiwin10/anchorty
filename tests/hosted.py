from __future__ import annotations

from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr

from anchorty.llm.client import LLMClient
from anchorty.server.config import ServerSettings
from anchorty.server.db import ServerDB
from anchorty.server.providers import Clients
from anchorty.server.service import Service
from anchorty.server.worker import Worker


class SimClients(Clients):
    """Real key handling, simulated AI."""

    def __init__(self, base, db):  # noqa: ANN001
        super().__init__(base, db)
        from simulator import build_simulator

        self.fake = build_simulator()
        self.checks: dict[str, str] = {}

    def models(self, provider: str, secret: str) -> list[str]:
        return ["big-model", "small-model"]

    def _client(self, provider, secret, scope, model=""):  # noqa: ANN001, ANN202
        routes = {r: [("fake", f"sim-{r}")] for r in ("generator", "agent", "judge")}
        if model:
            routes["agent"] = [("fake", model)]
        settings = self.settings_for(provider, secret).model_copy(update={"agent_model_override": model})
        return settings, LLMClient(settings=self.base, store=self.db.store, providers={"fake": self.fake}, role_models=routes, cache_scope=scope)

    def check(self, provider: str, secret: str) -> str:
        return self.checks.get(secret, "working")


@pytest.fixture
def service(settings, store) -> Service:
    config = ServerSettings(secret_key=SecretStr(Fernet.generate_key().decode()), google_client_id="gid", google_client_secret=SecretStr("gsecret"))
    db = ServerDB(store, config.secret_key.get_secret_value())
    return Service(config, settings, store, db, SimClients(settings, db))


@pytest.fixture
def worker(service) -> Worker:
    return Worker(service, poll_s=0.01)


@pytest.fixture
def new_agent(service, hr_docs):  # noqa: ANN001, ANN201
    """An agent with its files in place, ready for `prepare`."""

    def make(user: dict, unattended: bool = True, funding: str = "own") -> str:
        if funding == "own":
            service.db.save_key(user["id"], "groq", "gsk_test_1234", "working")
        agent_id = service.create_agent(user, "I need an assistant that answers HR policy questions for shore staff.", "groq", funding, unattended)
        docs = Path(service.db.owner(agent_id)["root_dir"]) / "documents"
        for p in hr_docs.iterdir():
            (docs / p.name).write_bytes(p.read_bytes())
        return agent_id

    return make


def drain(worker: Worker, limit: int = 10) -> None:
    for _ in range(limit):
        if not worker.step():
            return
