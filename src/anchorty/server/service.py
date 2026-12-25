"""What the web process and the worker share: the pieces wired together, and the operations both need."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from anchorty.config import Settings, get_settings
from anchorty.config.settings import PROJECT_ROOT
from anchorty.persistence.store import Store, get_store
from anchorty.pipeline import Factory, Workspace
from anchorty.server.config import ServerSettings, load_server_settings
from anchorty.server.db import ServerDB
from anchorty.server.providers import Clients

# Where an agent is, from its owner's point of view.
COLLECTING, READING, QUESTIONS, CHECKING, REVIEW = "collecting", "reading", "questions", "checking", "review"
BUILDING, PAUSED, STOPPED, READY, FAILED = "building", "paused", "stopped", "ready", "failed"

WORKING = {"prepare": READING, "requirements": CHECKING, "recheck": CHECKING, "retest": BUILDING, "build": BUILDING, "trial": READY}  # job kind to stage


@dataclass
class Service:
    config: ServerSettings
    settings: Settings
    store: Store
    db: ServerDB
    clients: Clients

    def workspace(self, agent: dict) -> Workspace:
        return Workspace(agent["agent_id"], Path(agent["root_dir"]))

    def announce(self, agent_id: str, stage: str, reason: dict | None = None) -> None:
        """Tell anyone watching the agent that it moved on."""
        self.store.add_event(None, "status", stage, level="status", data={"type": "status", "stage": stage, "reason": reason}, agent_id=agent_id)

    def create_agent(self, user: dict, brief: str, provider: str, funding: str, unattended: bool) -> str:
        ws = Factory(self.settings, self.store, client=_NoClient()).new_workspace(brief)  # type: ignore[arg-type]
        self.db.add_agent(ws.agent_id, user["id"], provider, funding, unattended)
        return ws.agent_id

    def delete_agent(self, agent_id: str, root: Path) -> None:
        """Everything the agent left behind: files, search index, chats, events and cached AI answers. A build that is still
        running notices that its job is gone, stops, and calls this again to remove anything it wrote in the meantime."""
        self.db.forget_agent(agent_id)
        self.store.delete_agent(agent_id)
        self.store.cache_delete_scope(agent_id)
        if root.resolve().parent == self.settings.agents_dir.resolve():
            shutil.rmtree(root, ignore_errors=True)

    def delete_user(self, user_id: str) -> None:
        for agent in self.db.agents(user_id):
            self.delete_agent(agent["agent_id"], Path(agent["root_dir"]))
        self.db.delete_user(user_id)

    def tidy(self) -> None:
        for user_id in self.db.expired_guests():
            self.delete_user(user_id)
        self.db.drop_expired()


class _NoClient:
    """Creating a workspace needs no AI. Anything that tries to use one here is a bug and fails loudly."""


def build_service(settings: Settings | None = None, config: ServerSettings | None = None) -> Service:
    settings = settings or get_settings()
    config = config or load_server_settings(settings.data_dir)
    store = get_store(settings.db_path)
    db = ServerDB(store, config.secret_key.get_secret_value())
    return Service(config, settings, store, db, Clients(settings, db))


def seed_examples(service: Service) -> list[str]:
    from anchorty.pipeline.library import seed_demos

    return seed_demos(PROJECT_ROOT / "demos", service.settings, service.store)
