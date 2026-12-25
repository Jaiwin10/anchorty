"""People ask, gaps show, the owner acts. Without the owner reading along."""

from __future__ import annotations

import pytest
from test_api import _code, app, browser  # noqa: F401 - fixtures
from test_share import ASK, ON, owner  # noqa: F401 - fixtures

BRACES = [f"What percentage of orthodontic braces does the dental plan reimburse{x}" for x in ("?", " please?", " today?")]


@pytest.fixture
def shared(owner, browser):  # noqa: ANN001, ANN201, F811
    c, url = owner
    slug = c.put(f"{url}/share", json={**ON, "contact": True, "suggested": ["How much leave do I get?"]}).json()["slug"]
    return c, url, browser(), f"/api/v1/public/{slug}"


def test_unanswered_questions_become_gaps_grouped_by_meaning(shared):
    c, url, visitor, public = shared
    for q in BRACES:
        assert visitor.post(f"{public}/chat", json={"text": q}).json()["message"]["declined"] is True
    good = visitor.post(f"{public}/chat", json=ASK).json()
    c.post(f"{url}/chat", json={"text": "Will the owner's own football question be counted?"})
    seen = c.get(f"{url}/insights").json()
    assert (seen["questions"], seen["conversations"], seen["answered"]) == (4, 4, 1)
    [gap] = seen["gaps"]
    assert gap["times"] == 3 and gap["question"] in BRACES and set(gap["also"]) < set(BRACES) and gap["reasons"] == ["declined"]
    assert good["chat_id"] not in str(seen) and sum(d["questions"] for d in seen["per_day"]) == 4


def test_thumbs_down_makes_a_gap_and_can_be_changed(shared):
    c, url, visitor, public = shared
    said = visitor.post(f"{public}/chat", json=ASK).json()
    vote = {"chat_id": said["chat_id"], "message_id": said["message"]["id"], "helpful": False}
    assert visitor.post(f"{public}/feedback", json=vote).status_code == 204
    assert c.get(f"{url}/insights").json()["gaps"][0]["reasons"] == ["not_helpful"]
    visitor.post(f"{public}/feedback", json={**vote, "helpful": True})
    after = c.get(f"{url}/insights").json()
    assert after["gaps"] == [] and after["helpful"] == 1
    mine = c.post(f"{url}/chat", json=ASK).json()
    for bad in ({**vote, "chat_id": "c_other"}, {"chat_id": mine["chat_id"], "message_id": mine["message"]["id"], "helpful": False}):
        assert _code(visitor.post(f"{public}/feedback", json=bad)) == (404, "not_found")


def test_a_visitor_can_ask_for_a_human(shared):
    c, url, visitor, public = shared
    chat = visitor.post(f"{public}/chat", json={"text": BRACES[0]}).json()["chat_id"]
    assert visitor.post(f"{public}/contact", json={"contact": "sam@example.com", "note": "Please\ncall me", "chat_id": chat}).json() == {"sent": True}
    assert _code(visitor.post(f"{public}/contact", json={"contact": "x@example.com", "chat_id": "c_made_up"})) == (404, "not_found")
    [letter] = c.get(f"{url}/inbox").json()
    assert letter["contact"] == "sam@example.com" and letter["note"] == "Please call me" and letter["conversation"][0]["text"] == BRACES[0]
    assert c.delete(f"{url}/inbox/{letter['id']}").status_code == 204 and c.get(f"{url}/inbox").json() == []
    c.put(f"{url}/share", json=ON)
    assert _code(visitor.post(f"{public}/contact", json={"contact": "sam@example.com"})) == (409, "contact_off")


def test_the_owner_gets_the_conversation_as_it_was_when_the_message_was_sent(shared):
    c, url, visitor, public = shared
    chat = visitor.post(f"{public}/chat", json={"text": BRACES[0]}).json()["chat_id"]
    visitor.post(f"{public}/contact", json={"contact": "sam@example.com", "chat_id": chat})
    before = c.get(f"{url}/inbox").json()
    assert visitor.post(f"{public}/chat", json={**ASK, "chat_id": chat}).json()["chat_id"] == chat
    assert c.get(f"{url}/inbox").json() == before and [m["role"] for m in before[0]["conversation"]] == ["user", "assistant"]


def test_an_older_database_learns_to_keep_conversations(service):
    from anchorty.server.db import ServerDB

    service.db._run("ALTER TABLE contacts DROP COLUMN conversation_json")
    service.db._run("INSERT INTO contacts (agent_id, contact, note, created_at) VALUES ('a', 'old@example.com', '', 1)")
    db = ServerDB(service.store, service.config.secret_key.get_secret_value())
    db.add_contact("a", "new@example.com", "", None)
    assert [c["conversation_json"] for c in db.contacts("a")] == ["[]", "[]"]


def test_visitors_are_told_and_offered_questions(shared):
    c, url, visitor, public = shared
    page = visitor.get(public).json()
    assert page["questions_seen_by_owner"] is True and page["takes_messages"] is True and page["suggested"] == ["How much leave do I get?"]
    offered = c.get(f"{url}/suggestions").json()
    passed = {q["question"] for q in c.get(f"{url}/results").json()["questions"] if q["passed"] and q["type"] == "answers"}
    assert offered and set(offered) <= passed


def test_everything_people_said_goes_with_the_agent(shared, service):
    c, url, visitor, public = shared
    said = visitor.post(f"{public}/chat", json=ASK).json()
    visitor.post(f"{public}/feedback", json={"chat_id": said["chat_id"], "message_id": said["message"]["id"], "helpful": True})
    visitor.post(f"{public}/contact", json={"contact": "sam@example.com"})
    c.delete(url)
    for table in ("contacts", "message_votes", "chat_messages", "chats"):
        assert service.db._all(f"SELECT * FROM {table}") == []
