"""What strangers can and cannot do with a shared agent."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from hosted import drain
from test_api import _code, _new, app, browser, sign_in  # noqa: F401 - fixtures

from anchorty.llm.base import LLMUnavailableError
from anchorty.server.app import create_app
from anchorty.server.share import site_origin

ASK = {"text": "How many days of paid annual leave do shore staff receive per calendar year?"}
ON = {"enabled": True, "understood_quotes": True}


@pytest.fixture
def owner(browser, worker, hr_docs):  # noqa: ANN001, ANN201, F811
    c = browser()
    sign_in(c, "ada")
    aid = _new(c, hr_docs, unattended=True)
    url = f"/api/v1/agents/{aid}"
    c.post(f"{url}/start")
    drain(worker)
    return c, url


def test_link_needs_a_tested_agent_an_account_and_a_confirmation(browser, worker, hr_docs):  # noqa: F811
    c = browser()
    aid = _new(c, hr_docs, unattended=True)
    url = f"/api/v1/agents/{aid}"
    assert c.get(f"{url}/share").json()["enabled"] is False
    assert _code(c.put(f"{url}/share", json=ON)) == (409, "not_tested_yet")
    c.post(f"{url}/start")
    drain(worker)
    assert _code(c.put(f"{url}/share", json=ON)) == (401, "sign_in_needed")
    sign_in(c, "ada")
    assert _code(c.put(f"{url}/share", json={"enabled": True})) == (409, "confirm_quotes")
    assert c.get(f"{url}/share").json()["slug"] is None
    assert c.put(f"{url}/share", json=ON).json()["url"].startswith("http://localhost:8000/a/")


def test_proof_page_hides_files_and_questions_until_the_owner_shows_them(owner, browser):  # noqa: F811
    c, url = owner
    slug = c.put(f"{url}/share", json=ON).json()["slug"]
    stranger = browser()
    page = stranger.get(f"/api/v1/public/{slug}")
    proof, results = page.json(), c.get(f"{url}/results").json()
    assert proof["score"] == results["score"] and proof["verdict"] == results["verdict"] and proof["by_type"] == results["by_type"]
    assert proof["attacks"]["total"] == len(results["attacks"]) and proof["weak_spots"]["failed_by_type"]
    assert proof["independent_judge"] is False  # the simulator plays both parts
    assert proof["details"] is None and "leave_policy" not in page.text and "groq" not in page.text
    assert not any(q["question"] in page.text for q in results["questions"])
    said = stranger.post(f"/api/v1/public/{slug}/chat", json=ASK).json()["message"]
    assert "24" in said["text"] and said["citations"][0]["quote"] and said["citations"][0]["source"] is None
    assert set(said) == {"id", "role", "text", "declined", "citations"}

    c.put(f"{url}/share", json={**ON, "show_details": True})
    shown = stranger.get(f"/api/v1/public/{slug}").json()["details"]
    assert "leave_policy.txt" in shown["files"] and len(shown["questions"]) == len(results["questions"])
    assert stranger.post(f"/api/v1/public/{slug}/chat", json=ASK).json()["message"]["citations"][0]["source"] == "leave_policy.txt"


def test_link_can_be_switched_off_and_keeps_its_address(owner, browser):  # noqa: F811
    c, url = owner
    slug = c.put(f"{url}/share", json=ON).json()["slug"]
    c.put(f"{url}/share", json={"enabled": False})
    s = browser()
    assert _code(s.get(f"/api/v1/public/{slug}")) == (410, "link_off") and _code(s.post(f"/api/v1/public/{slug}/chat", json=ASK)) == (410, "link_off")
    assert c.put(f"{url}/share", json=ON).json()["slug"] == slug and s.get(f"/api/v1/public/{slug}").status_code == 200
    assert _code(s.get("/api/v1/public/0123456789abcdef")) == (404, "not_found")
    c.delete(url)
    assert _code(s.get(f"/api/v1/public/{slug}")) == (404, "not_found")


def test_strangers_share_a_daily_allowance_and_cannot_flood(owner, service):
    c, url = owner
    slug = c.put(f"{url}/share", json={**ON, "daily_messages": 2}).json()["slug"]
    talk = f"/api/v1/public/{slug}/chat"
    s = TestClient(create_app(service), base_url="http://localhost:8000")
    assert [s.post(talk, json=ASK).status_code for _ in range(2)] == [200, 200]
    assert _code(s.post(talk, json=ASK)) == (429, "daily_limit")
    codes = [s.post(talk, json=ASK).json()["error"]["code"] for _ in range(8)]
    assert codes[-1] == "too_fast"
    assert c.post(f"{url}/chat", json=ASK).status_code == 200  # the owner is not affected


def test_visitors_learn_nothing_about_the_owners_key(owner, browser, service):  # noqa: F811
    c, url = owner
    slug = c.put(f"{url}/share", json=ON).json()["slug"]
    s = browser()

    def refused(_m, _model):  # noqa: ANN001, ANN202
        raise LLMUnavailableError("Groq rejected the API key (401) gsk_secret")

    service.clients.fake.routes.insert(0, ("## Output contract", refused))
    broken = s.post(f"/api/v1/public/{slug}/chat", json=ASK)
    service.clients.fake.routes.pop(0)
    c.delete("/api/v1/keys/groq")
    missing = s.post(f"/api/v1/public/{slug}/chat", json=ASK)
    assert _code(broken) == _code(missing) == (503, "unavailable") and broken.text == missing.text


def test_public_conversations_are_apart_from_each_other_and_from_the_owners(owner, browser):  # noqa: F811
    c, url = owner
    slug = c.put(f"{url}/share", json=ON).json()["slug"]
    mine = c.post(f"{url}/chat", json=ASK).json()["chat_id"]
    s = browser()
    first = s.post(f"/api/v1/public/{slug}/chat", json=ASK).json()["chat_id"]
    assert s.post(f"/api/v1/public/{slug}/chat", json={**ASK, "chat_id": first}).json()["chat_id"] == first
    assert _code(s.post(f"/api/v1/public/{slug}/chat", json={**ASK, "chat_id": mine})) == (404, "not_found")
    assert [x["id"] for x in c.get(f"{url}/chats").json()] == [mine]


def test_agent_keys_work_once_shown_and_stop_when_deleted(owner, browser):  # noqa: F811
    c, url = owner
    made = c.post(f"{url}/api-keys", json={"name": "website", "daily_messages": 2}).json()
    assert made["key"].startswith("ak_") and "key" not in c.get(f"{url}/api-keys").json()[0]
    program = browser()
    auth = {"authorization": f"Bearer {made['key']}"}
    said = program.post("/api/v1/ask", json=ASK, headers=auth).json()
    assert "24" in said["message"]["text"] and said["message"]["citations"][0]["source"] == "leave_policy.txt"
    assert program.post("/api/v1/ask", json={**ASK, "chat_id": said["chat_id"]}, headers=auth).status_code == 200
    assert _code(program.post("/api/v1/ask", json=ASK, headers=auth)) == (429, "daily_limit")
    assert _code(program.post("/api/v1/ask", json=ASK)) == _code(program.post("/api/v1/ask", json=ASK, headers={"authorization": "Bearer ak_nope"})) == (401, "key_refused")
    assert program.get(url, headers=auth).status_code == 404  # good for asking, nothing else
    c.delete(f"{url}/api-keys/{made['id']}")
    assert _code(program.post("/api/v1/ask", json=ASK, headers=auth)) == (401, "key_refused")


def test_only_shared_agents_that_allow_it_can_be_embedded(owner, service, tmp_path):
    c, url = owner
    (tmp_path / "index.html").write_text("app")
    s = TestClient(create_app(service, web_dir=tmp_path), base_url="http://localhost:8000")
    slug = c.put(f"{url}/share", json=ON).json()["slug"]

    def frames(path: str) -> tuple[str | None, str | None]:
        h = s.get(path).headers
        return h.get("x-frame-options"), h.get("content-security-policy")

    assert frames(f"/a/{slug}") == ("DENY", None)
    saved = c.put(f"{url}/share", json={**ON, "embed": True, "embed_sites": ["shop.example", "https://www.shop.example/"]}).json()
    assert saved["embed_sites"] == ["https://shop.example", "https://www.shop.example"] and f"/a/{slug}?embed=1" in saved["embed_code"]
    assert frames(f"/a/{slug}?embed=1") == (None, "frame-ancestors 'self' https://shop.example https://www.shop.example")
    assert frames("/agents") == frames(f"/p/{slug}") == frames("/a/other") == ("DENY", None)
    c.put(f"{url}/share", json={"enabled": False, "embed": True})
    assert frames(f"/a/{slug}") == ("DENY", None)


@pytest.mark.parametrize("bad", ["*", "https://a.example; script-src *", "javascript:alert(1)", "http://shop.example", "https://shop.example/page", "shop", "https://x.example 'unsafe'", ""])
def test_embed_sites_cannot_smuggle_anything_into_the_header(bad):
    with pytest.raises(ValueError):
        site_origin(bad)


def test_requests_that_make_no_sense_do_not_use_up_the_allowance(owner, browser):  # noqa: F811
    c, url = owner
    slug = c.put(f"{url}/share", json={**ON, "daily_messages": 1}).json()["slug"]
    s = browser()
    for _ in range(3):
        assert _code(s.post(f"/api/v1/public/{slug}/chat", json={**ASK, "chat_id": "c_made_up"})) == (404, "not_found")
    assert s.post(f"/api/v1/public/{slug}/chat", json=ASK).status_code == 200
    key = c.post(f"{url}/api-keys", json={"name": "k", "daily_messages": 1}).json()["key"]
    auth = {"authorization": f"Bearer {key}"}
    assert s.post("/api/v1/ask", json={**ASK, "chat_id": "c_made_up"}, headers=auth).status_code == 404
    assert s.post("/api/v1/ask", json=ASK, headers=auth).status_code == 200


def test_a_message_sent_twice_is_answered_and_counted_once(owner, browser, service):  # noqa: F811
    import threading
    import uuid

    c, url = owner
    slug = c.put(f"{url}/share", json={**ON, "daily_messages": 1}).json()["slug"]
    s, fake = browser(), service.clients.fake
    for client, path in ((c, f"{url}/chat"), (s, f"/api/v1/public/{slug}/chat")):
        body = {**ASK, "client_id": str(uuid.uuid4())}
        first = client.post(path, json=body).json()
        n = len(fake.calls)
        assert client.post(path, json=body).json() == first and len(fake.calls) == n
        assert len(service.db.messages(first["chat_id"])) == 2
    assert first["message"]["citations"][0]["source"] is None  # a repeated public answer hides the same things
    assert _code(c.post(f"{url}/chat", json={**ASK, "client_id": "1"})) == (422, "invalid_input")

    entered, go = threading.Event(), threading.Event()

    def slow(_m, _model):  # noqa: ANN001, ANN202
        entered.set()
        go.wait(10)
        raise LLMUnavailableError("down")

    body = {**ASK, "client_id": str(uuid.uuid4())}
    fake.routes.insert(0, ("## Output contract", slow))
    codes: list[int] = []
    t = threading.Thread(target=lambda: codes.append(c.post(f"{url}/chat", json=body).status_code))
    t.start()
    assert entered.wait(10)
    assert _code(c.post(f"{url}/chat", json=body)) == (409, "still_answering")
    go.set()
    t.join()
    fake.routes.pop(0)
    assert codes == [503]
    assert c.post(f"{url}/chat", json=body).status_code == 200  # the failed attempt does not block the next


def test_a_reused_id_never_shows_a_visitor_the_chat_of_another(owner, browser):  # noqa: F811
    c, url = owner
    path = f"/api/v1/public/{c.put(f'{url}/share', json=ON).json()['slug']}/chat"
    weak = "0" * 20
    first = browser().post(path, json={**ASK, "client_id": weak}).json()
    other = browser().post(path, json={"text": "Who approves a business trip?", "client_id": weak}).json()
    assert other["chat_id"] != first["chat_id"] and other["message"]["id"] != first["message"]["id"]
