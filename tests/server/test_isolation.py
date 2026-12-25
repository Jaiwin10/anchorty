"""Nobody reaches somebody else's agent. The check walks every route the app has, so a new one is covered the day it is added."""

from __future__ import annotations

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from hosted import drain

from anchorty.server.app import create_app

BODIES = {
    "questions": {"answers": {}}, "review": {"name": "Stolen"}, "resume": {}, "chat": {"text": "hello there"}, "pay-with": {"pay_with": "groq"},
    "conflicts": {"choice": "both"}, "corrections": {"question": "Is this right at all?", "kind": "decline"}, "share": {"enabled": True, "understood_quotes": True},
    "api-keys": {"name": "mine"}, "pages": {"url": "https://a.example/"}, "watch": {"mode": "notify"}, "trials": {"model": "big-model"}, "model": {"model": "big-model"},
}

OWNER_ONLY = ("/trials", "/insights", "/inbox", "/export", "/corrections", "/share", "/api-keys", "/changes")  # reads that exist only for the owner, examples included


def _routes(app) -> list[tuple[str, str]]:  # noqa: ANN001
    found = []

    def walk(routes, prefix: str = "") -> None:  # noqa: ANN001
        for r in routes:
            if isinstance(r, APIRoute):
                path = r.path if r.path.startswith("/api") else prefix + r.path
                found.extend((m, path) for m in r.methods if "{agent_id}" in path)
            elif inner := getattr(r, "original_router", None) or getattr(r, "router", None):
                walk(inner.routes, prefix)

    walk(app.routes)
    return sorted(set(found))


@pytest.fixture
def setting(service, worker, new_agent):  # noqa: ANN001, ANN201
    owner, thief = service.db.create_guest(24), service.db.create_guest(24)
    aid = new_agent(owner)
    service.db.save_key(thief["id"], "groq", "gsk_thief_0000", "working")
    service.db.begin(aid, ("collecting",), "reading", "prepare")
    drain(worker)
    chat = service.db.open_chat(aid, owner["id"], "private")
    conflict = service.db.store and "k"
    app = create_app(service)

    def client(user: dict | None) -> TestClient:
        c = TestClient(app, base_url="http://localhost:8000")
        if user:
            c.cookies.set("anchorty", service.db.open_session(user, 1)[0])
        return c

    return app, aid, chat, conflict, client, owner, thief


def _call(c: TestClient, method: str, path: str, aid: str, chat: str):  # noqa: ANN202
    url = path.replace("{agent_id}", aid).replace("{chat_id}", chat).replace("{key}", "k").replace("{name}", "leave_policy.txt").replace("{version}", "1")
    url = url.replace("{correction_id}", "k1").replace("{key_id}", "key_1").replace("{contact_id}", "1")
    parts = path.split("{agent_id}/")[-1].split("/")[0]
    if method == "POST" and parts == "files":
        return c.post(url, files={"file": ("a.txt", b"some readable text in here")})
    return c.request(method, url, json=BODIES.get(parts) if method in ("POST", "PUT") else None)


def test_every_agent_route_refuses_strangers(setting, service):
    app, aid, chat, _k, client, owner, thief = setting
    routes = _routes(app)
    assert len(routes) >= 20, routes
    before = service.db.agent(aid, owner["id"])
    for who in (thief, None):
        for method, path in routes:
            r = _call(client(who), method, path, aid, chat)
            assert r.status_code == 404 and r.json()["error"]["code"] == "not_found", (method, path, r.status_code, r.text[:200])
            missing = _call(client(who), method, path, "no-such-agent", chat)
            assert missing.json() == r.json(), "a stranger can tell that this agent exists"
    assert service.db.agent(aid, owner["id"]) == before
    assert client(thief).get("/api/v1/agents").json() == []


def test_examples_can_be_read_by_all_and_changed_by_none(setting, service):
    app, aid, chat, _k, client, _owner, thief = setting
    with service.store._conn() as c:
        c.execute("UPDATE agents SET origin='demo' WHERE id=?", (aid,))
        c.execute("DELETE FROM hosted_agents WHERE agent_id=?", (aid,))
    for method, path in _routes(app):
        if path.endswith("/events"):
            continue  # endless by design; it uses the same access check as the other reads
        r = _call(client(thief), method, path, aid, chat)
        reads = method == "GET" and not path.endswith(OWNER_ONLY) and "{chat_id}" not in path
        assert (r.status_code == 200) if reads or path.endswith("/chat") else (r.status_code == 404), (method, path, r.status_code, r.text[:200])


def test_one_visitors_chats_with_an_example_are_not_shown_to_another(setting, service):
    app, aid, chat, _k, client, owner, thief = setting
    with service.store._conn() as c:
        c.execute("UPDATE agents SET origin='demo' WHERE id=?", (aid,))
        c.execute("DELETE FROM hosted_agents WHERE agent_id=?", (aid,))
    assert [x["id"] for x in client(owner).get(f"/api/v1/agents/{aid}/chats").json()] == [chat]
    assert client(thief).get(f"/api/v1/agents/{aid}/chats").json() == []
    assert client(thief).get(f"/api/v1/agents/{aid}/chats/{chat}").status_code == 404
    assert client(thief).post(f"/api/v1/agents/{aid}/chat", json={"text": "hi there", "chat_id": chat}).status_code == 404
