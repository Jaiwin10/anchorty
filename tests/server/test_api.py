"""The whole journey over HTTP, as the interface will make it."""

from __future__ import annotations

import json
import re
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from hosted import drain

from anchorty.llm.base import LLMUnavailableError
from anchorty.server.app import create_app

BRIEF = "I need an assistant that answers HR policy questions for shore staff."


def _google(req: httpx.Request) -> httpx.Response:
    if req.url.host == "oauth2.googleapis.com":
        form = parse_qs(req.content.decode())
        assert form["code_verifier"] and form["client_secret"] == ["gsecret"]
        return httpx.Response(200, json={"access_token": form["code"][0]})
    who = req.headers["authorization"].removeprefix("Bearer ")
    return httpx.Response(200, json={"sub": f"sub-{who}", "email": f"{who}@example.com", "name": who.title()})


@pytest.fixture
def app(service):  # noqa: ANN001, ANN201
    return create_app(service, google_transport=httpx.MockTransport(_google))


@pytest.fixture
def browser(app):  # noqa: ANN001, ANN201
    def open_one() -> TestClient:
        return TestClient(app, base_url="http://localhost:8000", follow_redirects=False)

    return open_one


def sign_in(client: TestClient, who: str) -> httpx.Response:
    start = client.get("/api/v1/auth/google/start", params={"next": "/agents"})
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    return client.get("/api/v1/auth/google/callback", params={"code": who, "state": state})


def _new(client: TestClient, hr_docs, **kw) -> str:  # noqa: ANN001, ANN003
    assert client.put("/api/v1/keys/groq", json={"key": "gsk_secret_value_9876"}).status_code == 200
    made = client.post("/api/v1/agents", json={"brief": BRIEF, "pay_with": "groq", **kw})
    assert made.status_code == 201, made.text
    aid = made.json()["id"]
    for p in sorted(hr_docs.iterdir()):
        r = client.post(f"/api/v1/agents/{aid}/files", files={"file": (p.name, p.read_bytes())})
        assert r.status_code == 201 and r.json()["status"] == "ok"
    return aid


def _code(r: httpx.Response) -> tuple[int, str]:
    return r.status_code, r.json()["error"]["code"]


def test_the_whole_journey(browser, worker, hr_docs):
    c = browser()
    assert c.get("/api/v1/me").json()["user"] is None
    aid = _new(c, hr_docs)
    url = f"/api/v1/agents/{aid}"
    assert c.get("/api/v1/me").json()["user"]["kind"] == "guest"

    assert c.post(f"{url}/start").json()["stage"] == "reading"
    assert _code(c.post(f"{url}/start")) == (409, "wrong_stage")
    drain(worker)
    [q1, _q2] = c.get(f"{url}/questions").json()
    assert q1["question"] and q1["why"] and q1["default"]
    assert c.post(f"{url}/questions", json={"answers": {q1["id"]: "Shore staff only"}}).json()["stage"] == "checking"
    drain(worker)

    review = c.get(f"{url}/review").json()
    statuses = {t["topic"]: t for t in review["answers"]}
    assert statuses["annual leave entitlement"]["status"] == "can_answer" and statuses["annual leave entitlement"]["quotes"]
    assert statuses["dental insurance coverage"]["status"] == "cannot_answer"
    edited = c.put(f"{url}/review", json={"name": "Leave Helper", "answers": ["annual leave entitlement", "sick leave", "parental leave"], "declines": ["legal advice"]})
    assert edited.json()["stage"] == "checking"  # a new topic has to be looked up
    drain(worker)
    review = c.get(f"{url}/review").json()
    assert review["name"] == "Leave Helper" and all(t["status"] != "unchecked" for t in review["answers"])
    assert c.put(f"{url}/review", json={"tone": "short and warm"}).json()["stage"] == "review"  # nothing to look up

    assert c.post(f"{url}/build").json()["stage"] == "building"
    drain(worker)
    agent = c.get(url).json()
    assert agent["stage"] == "ready" and agent["name"] == "Leave Helper" and agent["verdict"] in ("ready", "ready_with_caveats", "not_ready")
    q = agent["progress"]["questions"]
    assert q["done"] == q["total"] == len(q["results"]) and agent["progress"]["phase"] == "finishing"

    results = c.get(f"{url}/results").json()
    assert results["score"] == agent["score"] and results["questions"][0]["passed"] is False and results["questions"][0]["why_failed"]
    assert set(results["by_type"]) == {"answers", "tricky", "declines"} and results["attacks"]
    assert [v["current"] for v in c.get(f"{url}/versions").json()].count(True) == 1
    assert "Quality report" in c.get(f"{url}/report").text
    assert c.get(f"{url}/export").content[:2] == b"PK"

    said = c.post(f"{url}/chat", json={"text": "How many days of paid annual leave do shore staff receive per calendar year?"}).json()
    assert "24" in said["message"]["text"] and said["message"]["citations"] and said["message"]["tested"] is True
    more = c.post(f"{url}/chat", json={"text": "And how much sick leave do shore staff get?", "chat_id": said["chat_id"]}).json()
    assert more["chat_id"] == said["chat_id"]
    assert [m["role"] for m in c.get(f"{url}/chats/{said['chat_id']}").json()["messages"]] == ["user", "assistant"] * 2


def test_ruling_and_retest(browser, worker, hr_docs):
    c = browser()
    aid = _new(c, hr_docs, unattended=True)
    url = f"/api/v1/agents/{aid}"
    c.post(f"{url}/start")
    drain(worker)
    conflict = next(x for x in c.get(f"{url}/conflicts").json() if x["subject"].lower() == "annual leave")
    asked = c.post(f"{url}/chat", json={"text": "How many days of paid annual leave do shore staff receive per calendar year?"}).json()
    assert conflict["key"] in asked["message"]["conflicts"]
    side = next(s for s in conflict["statements"] if s["source"] == "leave_policy.txt")
    assert _code(c.put(f"{url}/conflicts/{conflict['key']}", json={"choice": "source", "claim_id": "c999"})) == (422, "invalid_input")
    assert c.put(f"{url}/conflicts/{conflict['key']}", json={"choice": "source", "claim_id": side["claim_id"]}).json()["applied"] is False
    assert c.get(url).json()["needs_retest"] is True
    assert c.post(f"{url}/resume").json()["stage"] == "building"
    drain(worker)
    assert c.get(url).json()["needs_retest"] is False
    assert next(x for x in c.get(f"{url}/conflicts").json() if x["key"] == conflict["key"])["applied"] is True


def test_events_can_be_followed_and_picked_up_again(browser, worker, hr_docs, app, monkeypatch):
    monkeypatch.setattr("anchorty.server.app.STREAM_S", 1.5)
    c = browser()
    aid = _new(c, hr_docs, unattended=True)
    c.post(f"/api/v1/agents/{aid}/start")
    drain(worker)

    def read(**kw) -> list[dict]:  # noqa: ANN003
        text = c.get(f"/api/v1/agents/{aid}/events", **kw).text
        return [json.loads(x) for x in re.findall(r"^data: (\{.+\})$", text, re.M)]

    every = read()
    ids = [e["id"] for e in every]
    assert ids == sorted(set(ids)) and every[-1] == {**every[-1], "type": "status", "stage": "ready"}
    assert {"phase", "draft_ready", "conflicts_found", "question", "score", "repair", "attack", "done", "status"} <= {e["type"] for e in every}
    half = ids[len(ids) // 2]
    assert [e["id"] for e in read(headers={"Last-Event-ID": str(half)})] == [i for i in ids if i > half]
    assert read(params={"after": c.get(f"/api/v1/agents/{aid}").json()["progress"]["last_event_id"]}) == []


def test_guest_work_moves_into_the_account_even_mid_build(browser, worker, hr_docs, service):
    c = browser()
    aid = _new(c, hr_docs, unattended=True)
    c.post(f"/api/v1/agents/{aid}/start")
    worker.step()
    guest_cookie = c.cookies.get("anchorty")
    back = sign_in(c, "ada")
    assert back.headers["location"] == "/agents" and c.cookies.get("anchorty") != guest_cookie
    assert c.get("/api/v1/me").json()["user"]["email"] == "ada@example.com"
    drain(worker)
    assert c.get(f"/api/v1/agents/{aid}").json()["stage"] == "ready"
    old = browser()
    old.cookies.set("anchorty", guest_cookie)
    assert old.get("/api/v1/me").json()["user"] is None

    again = browser()
    sign_in(again, "ada")
    assert [a["id"] for a in again.get("/api/v1/agents").json()] == [aid]


def test_sign_in_cannot_be_forged_or_redirected_elsewhere(browser):
    c = browser()
    start = c.get("/api/v1/auth/google/start", params={"next": "//evil.example"})
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    assert c.get("/api/v1/auth/google/callback", params={"code": "eve", "state": "other"}).headers["location"] == "/?sign_in=expired"
    c.get("/api/v1/auth/google/start", params={"next": "//evil.example"})
    assert browser().get("/api/v1/auth/google/callback", params={"code": "eve", "state": state}).headers["location"] == "/?sign_in=expired"
    fresh = c.get("/api/v1/auth/google/start", params={"next": "//evil.example"})
    state = parse_qs(urlparse(fresh.headers["location"]).query)["state"][0]
    assert c.get("/api/v1/auth/google/callback", params={"code": "eve", "state": state}).headers["location"] == "/"


def test_keys_are_checked_hidden_and_encrypted(browser, service):
    c = browser()
    service.clients.checks["gsk_wrong_key_000"] = "refused"
    assert _code(c.put("/api/v1/keys/groq", json={"key": "gsk_wrong_key_000"})) == (422, "key_refused")
    saved = c.put("/api/v1/keys/groq", json={"key": "gsk_secret_value_9876"})
    assert saved.json() == {"provider": "groq", "last4": "9876", "status": "working"}
    assert "gsk_secret_value" not in c.get("/api/v1/me").text
    bad = c.put("/api/v1/keys/groq", json={"key": "gsk has spaces in it"})
    assert bad.status_code == 422 and "has spaces" not in bad.text
    assert b"gsk_secret_value" not in service.store.db_path.read_bytes()
    assert c.put("/api/v1/keys/ollama", json={"key": "x" * 20}).status_code == 422  # only the listed providers


def test_new_key_restarts_a_build_that_was_waiting_for_it(browser, worker, hr_docs, service):
    c = browser()
    aid = _new(c, hr_docs, unattended=True)

    def refused(_m, _model):  # noqa: ANN001, ANN202
        raise LLMUnavailableError("Groq rejected the API key (401)")

    service.clients.fake.routes.insert(0, ("agent architect", refused))
    c.post(f"/api/v1/agents/{aid}/start")
    drain(worker)
    assert c.get(f"/api/v1/agents/{aid}").json()["reason"]["code"] == "key_refused"
    service.clients.fake.routes.pop(0)
    c.put("/api/v1/keys/groq", json={"key": "gsk_better_value_1111"})
    drain(worker)
    assert c.get(f"/api/v1/agents/{aid}").json()["stage"] == "ready"


def test_files_are_judged_one_by_one(browser, service):
    c = browser()
    c.put("/api/v1/keys/groq", json={"key": "gsk_secret_value_9876"})
    aid = c.post("/api/v1/agents", json={"brief": BRIEF, "pay_with": "groq"}).json()["id"]
    url = f"/api/v1/agents/{aid}/files"

    def add(name: str, data: bytes) -> dict:
        return c.post(url, files={"file": (name, data)}).json()

    good = b"Shore staff receive 24 days of paid annual leave."
    assert add("../../etc/leave policy.txt", good)["name"] == "leave policy.txt"
    assert add("leave policy.txt", good)["name"] == "leave policy (2).txt"
    assert add(".env.txt", good)["name"] == "env.txt"
    assert (add("scan.pdf", b"%PDF-1.4 junk")["problem"], add("clip.mp4", b"mp4")["problem"], add("blank.txt", b" ")["problem"]) == (
        "unreadable", "wrong_type", "no_readable_text")
    assert [f["name"] for f in c.get(url).json()] == ["env.txt", "leave policy (2).txt", "leave policy.txt"]
    assert c.delete(f"{url}/env.txt").status_code == 204 and c.delete(f"{url}/env.txt").status_code == 404
    service.config.max_files = 2
    assert _code(c.post(url, files={"file": ("more.txt", good)})) == (409, "too_many_files")
    assert _code(c.post(url, files={"file": ("big.txt", b"x" * (service.config.max_file_bytes + 2 * 1024 * 1024))})) == (413, "too_large")


def test_an_upload_that_hides_its_size_is_cut_off(app, browser):
    c = browser()

    def endless():  # noqa: ANN202
        for _ in range(40):
            yield b"x" * 1024 * 1024

    r = c.post("/api/v1/agents/x/files", content=endless(), headers={"content-type": "multipart/form-data; boundary=b"})
    assert r.status_code in (404, 413)
    assert _code(c.post("/api/v1/agents", content=endless(), headers={"content-type": "application/json"})) == (413, "too_large")


def test_free_builds_are_off_until_the_owner_opens_the_pool(browser, service, worker, hr_docs):
    a, b, d = browser(), browser(), browser()
    ask = {"brief": BRIEF, "pay_with": "free", "unattended": True}
    assert a.get("/api/v1/me").json()["free_build"] == "off"
    assert _code(a.post("/api/v1/agents", json=ask)) == (402, "key_needed")
    service.config.free_builds_per_day = 1
    assert _code(a.post("/api/v1/agents", json=ask)) == (401, "sign_in_needed")
    for who, c in (("ada", a), ("bob", b), ("cyd", d)):
        sign_in(c, who)
    first, second = (c.post("/api/v1/agents", json=ask).json()["id"] for c in (a, b))
    for c, aid in ((a, first), (b, second)):
        c.post(f"/api/v1/agents/{aid}/files", files={"file": ("leave.txt", (hr_docs / "leave_policy.txt").read_bytes())})
    assert a.post(f"/api/v1/agents/{first}/start").json()["pays"] == "pool"
    assert _code(b.post(f"/api/v1/agents/{second}/start")) == (402, "free_build_all_taken")
    assert _code(d.post("/api/v1/agents", json=ask)) == (402, "free_build_all_taken")
    assert a.get("/api/v1/me").json()["free_build"] == "used"
    a.delete("/api/v1/me")  # deleting the account does not earn another one
    sign_in(a, "ada")
    assert a.get("/api/v1/me").json()["free_build"] == "used"


def test_site_key_only_pays_for_chats_within_the_owners_allowance(browser, service, worker, hr_docs):
    maker = browser()
    aid = _new(maker, hr_docs, unattended=True)
    maker.post(f"/api/v1/agents/{aid}/start")
    drain(worker)
    with service.store._conn() as conn:
        conn.execute("UPDATE agents SET origin='demo' WHERE id=?", (aid,))
        conn.execute("DELETE FROM hosted_agents WHERE agent_id=?", (aid,))
    c = browser()
    [card] = c.get("/api/v1/examples").json()
    assert card["id"] == aid and c.get(f"/api/v1/agents/{aid}/results").status_code == 200
    ask = {"text": "How many days of annual leave do shore staff get?"}
    assert _code(c.post(f"/api/v1/agents/{aid}/chat", json=ask)) == (402, "key_needed")
    service.config.free_chats_per_day = 1
    # the allowance is read when the app is made, like every other setting the owner changes
    c2 = TestClient(create_app(service), base_url="http://localhost:8000")
    assert c2.post(f"/api/v1/agents/{aid}/chat", json=ask).status_code == 200
    assert _code(c2.post(f"/api/v1/agents/{aid}/chat", json=ask)) == (429, "free_chats_used_up")
    c2.put("/api/v1/keys/groq", json={"key": "gsk_secret_value_9876"})
    assert c2.post(f"/api/v1/agents/{aid}/chat", json=ask).status_code == 200


def test_stopping_a_waiting_build_and_deleting_everything(browser, hr_docs, service):
    c = browser()
    aid = _new(c, hr_docs)
    url = f"/api/v1/agents/{aid}"
    c.post(f"{url}/start")
    assert c.post(f"{url}/stop").json()["reason"] == {"code": "stopped_by_user"}
    assert c.post(f"{url}/resume").json()["stage"] == "reading"
    folder = service.settings.agents_dir / aid
    assert folder.exists()
    assert c.delete("/api/v1/me").status_code == 204
    assert not folder.exists() and c.get(url).status_code == 404 and c.get("/api/v1/me").json()["user"] is None


def test_other_websites_cannot_act_for_a_visitor(browser):
    c = browser()
    r = c.put("/api/v1/keys/groq", json={"key": "gsk_secret_value_9876"}, headers={"origin": "https://evil.example"})
    assert _code(r) == (403, "wrong_origin")
    assert _code(c.post("/api/v1/auth/sign-out", headers={"sec-fetch-site": "cross-site"})) == (403, "wrong_origin")
    assert c.put("/api/v1/keys/groq", json={"key": "gsk_secret_value_9876"}, headers={"origin": "http://localhost:5173"}).status_code == 200


def test_guests_cannot_be_mass_produced_by_faking_addresses(browser, service):
    service.config.guests_per_hour = 3
    app = create_app(service)
    codes = []
    for i in range(5):
        c = TestClient(app, base_url="http://localhost:8000")
        codes.append(c.put("/api/v1/keys/groq", json={"key": "gsk_secret_value_9876"}, headers={"x-forwarded-for": f"9.9.9.{i}"}).status_code)
    assert codes == [200, 200, 200, 429, 429]


def test_built_interface_is_served_without_leaking_other_files(service, tmp_path):
    web = tmp_path / "dist"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<title>Anchorty</title>")
    (web / "assets" / "a.js").write_text("1")
    (tmp_path / "secret.txt").write_text("no")
    c = TestClient(create_app(service, web_dir=web), base_url="http://localhost:8000")
    assert "Anchorty" in c.get("/agents/abc/build").text and c.get("/assets/a.js").text == "1"
    assert c.get("/%2e%2e/secret.txt").text != "no"
    assert _code(c.get("/api/v1/nothing")) == (404, "not_found")


def test_resuming_a_paused_build_never_stops_the_one_that_just_restarted(browser, worker, hr_docs, service):
    c = browser()
    aid = _new(c, hr_docs, unattended=True)
    url = f"/api/v1/agents/{aid}"

    def used_up(_m, _model):  # noqa: ANN001, ANN202
        raise LLMUnavailableError("tokens per day (TPD). Please try again in 5m0s.")

    service.clients.fake.routes.insert(0, ("agent architect", used_up))
    c.post(f"{url}/start")
    drain(worker)
    paused = c.get(url).json()
    assert paused["stage"] == "paused" and paused["reason"]["retry_at"]

    seen = []

    def owner_clicks_resume(_m, _model):  # noqa: ANN001, ANN202
        if not seen:
            seen.append(c.get(url).json()["stage"])
            seen.append(c.post(f"{url}/resume").status_code)
        return architect(_m, _model)

    service.clients.fake.routes.pop(0)
    architect = dict(service.clients.fake.routes)["ANCHORTY's agent architect"]
    service.clients.fake.routes.insert(0, ("agent architect", owner_clicks_resume))
    service.db.run_now(aid)
    drain(worker)
    assert seen == ["building", 409]  # it already says it is building again
    assert c.get(url).json()["stage"] == "ready"


def test_description_can_be_edited_until_the_agent_is_started(browser, hr_docs, worker, service):
    c = browser()
    aid = _new(c, hr_docs)
    url = f"/api/v1/agents/{aid}"
    edited = c.put(url, json={"brief": "  Answer leave questions for new colleagues.  "}).json()
    assert edited["brief"] == "Answer leave questions for new colleagues." and edited["unattended"] is False
    assert c.put(url, json={"unattended": True}).json()["brief"] == edited["brief"]
    assert _code(c.put(url, json={"brief": "short"})) == (422, "invalid_input")
    c.post(f"{url}/start")
    assert _code(c.put(url, json={"brief": "Something else entirely, please."})) == (409, "wrong_stage")
    drain(worker)
    assert c.get(url).json()["stage"] == "ready"  # unattended: no questions, no review
    assert any(edited["brief"] in call["prompt"] for call in service.clients.fake.calls)


def test_strange_replies_from_google_end_in_a_message_not_a_crash(service):
    for reply in ([], "text", 7, None, {"no": "sub"}):
        def odd(req: httpx.Request, reply=reply) -> httpx.Response:
            return httpx.Response(200, json={"access_token": "x"} if req.url.host == "oauth2.googleapis.com" else reply)

        c = TestClient(create_app(service, google_transport=httpx.MockTransport(odd)), base_url="http://localhost:8000", follow_redirects=False)
        assert sign_in(c, "ada").headers["location"] == "/agents?sign_in=failed"
        assert c.get("/api/v1/me").json()["user"] is None


def test_an_edit_cannot_slip_into_a_build_that_was_just_approved(browser, worker, hr_docs, service):
    import threading

    c = browser()
    aid = _new(c, hr_docs)
    url = f"/api/v1/agents/{aid}"
    c.post(f"{url}/start")
    drain(worker)
    c.post(f"{url}/questions", json={"answers": {}})
    drain(worker)
    codes = []
    calls = [lambda: codes.append(("build", c.post(f"{url}/build").status_code))] * 2 + [lambda: codes.append(("edit", c.put(f"{url}/review", json={"name": "Too Late"}).status_code))] * 4
    threads = [threading.Thread(target=f) for f in calls]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(code for kind, code in codes if kind == "build") == [200, 409]
    name = c.get(f"{url}/review").json()["name"]
    assert (name == "Too Late") == any(code == 200 for kind, code in codes if kind == "edit")
    assert "reason_json" not in service.db.owner(aid)


def test_answers_of_a_discarded_repair_are_not_shown(service, new_agent):
    from anchorty.server import views

    aid = new_agent(service.db.create_guest(24))

    def tell(**data) -> None:  # noqa: ANN003
        service.store.add_event(None, "x", "x", level="progress", data=data, agent_id=aid)

    def a_round(*passed: bool) -> None:
        for i, ok in enumerate(passed, start=1):
            tell(type="question", done=i, total=len(passed), case_id=f"A{i}", question="q", passed=ok)

    def shown() -> list[bool]:
        return [r["passed"] for r in views.progress(service.store, aid)["questions"]["results"]]

    a_round(True, False)
    tell(type="score", score=0.5, pass_rate=0.5)
    a_round(True, True)
    tell(type="repair", score=1.0, previous_score=0.5, kept=True, fixed=1, broke=0)
    a_round(False)  # total differs only to keep this short
    assert shown() == [False]
    tell(type="repair", score=0.0, previous_score=1.0, kept=False, fixed=0, broke=2)
    assert shown() == [True, True]


def test_an_interrupted_build_with_a_score_is_not_called_ready(browser, worker, hr_docs, service):
    c = browser()
    aid = _new(c, hr_docs, unattended=True)
    url = f"/api/v1/agents/{aid}"

    def used_up(_m, _model):  # noqa: ANN001, ANN202
        raise LLMUnavailableError("tokens per day (TPD). Please try again in 5m0s.")

    service.clients.fake.routes.insert(0, ("ANCHORTY's critic", used_up))
    c.post(f"{url}/start")
    drain(worker)
    agent = c.get(url).json()
    assert service.db.owner(aid)["readiness"] and agent["stage"] == "paused"
    assert (agent["verdict"], agent["score"], agent["version"]) == ("testing", None, None)
    c.post(f"{url}/stop")
    assert c.get(url).json()["verdict"] == "not_built"
    service.clients.fake.routes.pop(0)
    c.post(f"{url}/resume")
    drain(worker)
    assert c.get(url).json()["score"] is not None and c.get(url).json()["verdict"].startswith(("ready", "not_ready"))


def test_only_the_interface_is_sent_compressed(service, tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<p>hello</p>" * 500)
    (tmp_path / "assets" / "a.js").write_text("let a = 1;" * 500)
    (tmp_path / "assets" / "a.webp").write_bytes(b"RIFF" * 500)
    c = TestClient(create_app(service, web_dir=tmp_path), base_url="http://localhost:8000")
    packed = {p: c.get(p).headers.get("content-encoding") for p in ("/", "/agents/x/build", "/assets/a.js", "/assets/a.webp", "/api/openapi.json", "/api/v1/me")}
    assert packed == {"/": "gzip", "/agents/x/build": "gzip", "/assets/a.js": "gzip", "/assets/a.webp": None, "/api/openapi.json": None, "/api/v1/me": None}
    assert c.get("/assets/a.js").text == "let a = 1;" * 500


def test_everyone_can_see_who_runs_the_site(monkeypatch, tmp_path):
    from anchorty.server.config import load_server_settings

    monkeypatch.setenv("ANCHORTY_OPERATOR_NAME", "Example Ltd")
    monkeypatch.setenv("ANCHORTY_OPERATOR_CONTACT", "hello@example.com")
    cfg = load_server_settings(tmp_path)
    assert (cfg.operator_name, cfg.operator_contact) == ("Example Ltd", "hello@example.com")


def test_an_unset_operator_is_empty(browser):
    assert browser().get("/api/v1/me").json()["operator"] == {"name": "", "contact": ""}
