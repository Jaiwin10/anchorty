"""Changing a finished agent while people keep using it."""

from __future__ import annotations

import pytest
from conftest import LEAVE
from hosted import drain
from test_api import _code, _new, app, browser, sign_in  # noqa: F401 - fixtures

TRAVEL = (b"TRAVEL RULES\n\nFlights longer than 6 hours may be booked in premium economy when the head of department has approved the trip in writing.\n\n"
          b"Hotel costs are refunded up to 180 dollars per night, and receipts must be handed in within 14 days after returning from the trip.")
LEAVE_Q = {"text": "How many days of paid annual leave do shore staff receive per calendar year?"}


@pytest.fixture
def ready(browser, worker, hr_docs):  # noqa: ANN001, ANN201, F811
    c = browser()
    aid = _new(c, hr_docs, unattended=True)
    url = f"/api/v1/agents/{aid}"
    c.post(f"{url}/start")
    drain(worker)
    assert c.get(url).json()["version"] == 1
    return c, url


def test_new_files_are_tested_while_the_old_version_keeps_answering(ready, worker, service):
    c, url = ready
    assert _code(c.post(f"{url}/resume")) == (409, "nothing_changed")
    v1 = c.get(f"{url}/results").json()
    changed = LEAVE.replace("24 days", "27 days").encode()
    assert c.post(f"{url}/files", params={"replaces": "leave_policy.txt"}, files={"file": ("leave_policy.txt", changed)}).json()["name"] == "leave_policy.txt"
    c.post(f"{url}/files", files={"file": ("travel.txt", TRAVEL)})
    c.delete(f"{url}/files/allowances.csv")
    agent = c.get(url).json()
    assert agent["needs_retest"] is True and agent["stage"] == "ready" and agent["version"] == 1
    assert "24" in c.post(f"{url}/chat", json=LEAVE_Q).json()["message"]["text"]

    assert c.post(f"{url}/resume").json()["stage"] == "building"
    worker.step()  # the preparation is done, the build is not
    during = c.get(url).json()
    assert during["version"] == 1 and during["verdict"] == v1["verdict"] and during["score"] == v1["score"]
    assert "24" in c.post(f"{url}/chat", json=LEAVE_Q).json()["message"]["text"]
    assert c.get(f"{url}/results").json() == v1
    drain(worker)

    after = c.get(url).json()
    assert after["stage"] == "ready" and after["version"] == 2 and after["needs_retest"] is False
    assert "27" in c.post(f"{url}/chat", json=LEAVE_Q).json()["message"]["text"]
    versions = c.get(f"{url}/versions").json()
    assert [(v["version"], v["test_set"], v["current"], v["based_on"]) for v in versions] == [(2, 2, True, 1), (1, 1, False, None)]
    assert c.get(f"{url}/results", params={"version": 1}).json() == {**v1, "current": False}

    diff = c.get(f"{url}/versions/2/changes").json()
    assert diff["since"] == 1 and diff["same_test_set"] is False and diff["new"] and diff["out_of_date"]
    old = {q["question"] for q in v1["questions"]}
    assert set(diff["out_of_date"]) <= old and not {q["question"] for q in diff["better"] + diff["worse"]} & set(diff["out_of_date"])
    unchanged = diff["unchanged"]["passed"] + diff["unchanged"]["failed"]
    assert unchanged + len(diff["better"]) + len(diff["worse"]) + len(diff["new"]) == len(c.get(f"{url}/results").json()["questions"])
    assert _code(c.get(f"{url}/versions/1/changes")) == (409, "first_version")


def test_restoring_brings_back_files_and_answers_but_loses_no_decisions(ready, worker):
    c, url = ready
    c.post(f"{url}/files", params={"replaces": "leave_policy.txt"}, files={"file": ("leave_policy.txt", LEAVE.replace("24 days", "27 days").encode())})
    c.post(f"{url}/resume")
    drain(worker)
    assert c.get(url).json()["version"] == 2
    fixed = c.post(f"{url}/corrections", json={"question": "How long is parental leave for primary caregivers?", "kind": "answer", "right_answer": "16 weeks of paid parental leave"})
    assert fixed.status_code == 201 and fixed.json()["source"] == "employee_handbook.md" and fixed.json()["status"] == "waiting_for_retest"
    back = c.post(f"{url}/versions/1/restore").json()
    assert back["version"] == 1 and back["needs_retest"] is True  # the correction is still waiting to be tested
    assert "24" in c.post(f"{url}/chat", json=LEAVE_Q).json()["message"]["text"]
    assert _code(c.post(f"{url}/versions/7/restore")) == (404, "not_found")
    c.post(f"{url}/resume")
    drain(worker)
    agent = c.get(url).json()
    assert agent["version"] == 3 and agent["needs_retest"] is False
    assert c.get(f"{url}/versions").json()[0]["based_on"] == 1
    assert c.get(f"{url}/corrections").json()[0]["status"] == "tested"
    diff = c.get(f"{url}/versions/3/changes").json()
    assert [n["question"] for n in diff["new"]] == ["How long is parental leave for primary caregivers?"] and diff["out_of_date"] == []


def test_corrections_need_evidence(ready):
    c, url = ready
    ask = {"question": "How long is parental leave for primary caregivers?", "kind": "answer"}
    assert _code(c.post(f"{url}/corrections", json={**ask, "right_answer": "20 weeks of paid parental leave"})) == (422, "not_in_files")
    assert _code(c.post(f"{url}/corrections", json=ask)) == (422, "invalid_input")
    assert c.get(url).json()["needs_retest"] is False
    made = c.post(f"{url}/corrections", json={"question": "Will I get a bonus this year?", "kind": "decline"}).json()
    assert c.get(url).json()["needs_retest"] is True
    assert c.delete(f"{url}/corrections/{made['id']}").status_code == 204 and c.get(url).json()["needs_retest"] is False


def test_taking_a_ruling_back_also_needs_a_retest(ready, worker):
    c, url = ready
    conflict = c.get(f"{url}/conflicts").json()[0]
    rule = f"{url}/conflicts/{conflict['key']}"
    c.put(rule, json={"choice": "source", "claim_id": conflict["statements"][0]["claim_id"]})
    c.post(f"{url}/resume")
    drain(worker)
    assert c.get(url).json()["needs_retest"] is False
    c.put(rule, json={"choice": "skip"})
    assert c.get(url).json()["needs_retest"] is True


def test_worker_dying_right_after_the_build_does_not_make_two_versions(ready, worker, service):
    c, url = ready
    c.post(f"{url}/corrections", json={"question": "Will I get a bonus this year?", "kind": "decline"})
    c.post(f"{url}/resume")
    real, crashed = service.db.finish, []

    def dies_once(job, *a, **kw):  # noqa: ANN001, ANN002, ANN003, ANN202
        if kw.get("release") and not crashed:
            crashed.append(1)
            service.db._run("UPDATE jobs SET lease_until=0 WHERE id=?", job["id"])
            return False
        return real(job, *a, **kw)

    service.db.finish = dies_once
    drain(worker)
    assert crashed and c.get(url).json()["version"] == 2
    assert [v["version"] for v in c.get(f"{url}/versions").json()] == [2, 1]


def test_an_agent_that_failed_for_lack_of_material_can_be_given_more(browser, worker, hr_docs):  # noqa: F811
    c = browser()
    c.put("/api/v1/keys/groq", json={"key": "gsk_secret_value_9876"})
    aid = c.post("/api/v1/agents", json={"brief": "An assistant for our leave policy", "pay_with": "groq", "unattended": True}).json()["id"]
    url = f"/api/v1/agents/{aid}"
    c.post(f"{url}/files", files={"file": ("tiny.txt", b"Leave is granted by the manager.")})
    c.post(f"{url}/start")
    drain(worker)
    assert c.get(url).json()["reason"]["code"] == "too_little_material"
    for p in hr_docs.iterdir():
        c.post(f"{url}/files", files={"file": (p.name, p.read_bytes())})
    c.post(f"{url}/resume")
    drain(worker)
    assert c.get(url).json()["stage"] == "ready" and c.get(url).json()["version"] == 1


def test_free_builds_do_not_include_retests(ready, service):
    c, url = ready
    service.db._run("UPDATE hosted_agents SET funding='pool'")
    c.post(f"{url}/corrections", json={"question": "Will I get a bonus this year?", "kind": "decline"})
    assert _code(c.post(f"{url}/resume")) == (402, "key_needed")
    assert c.put(f"{url}/pay-with", json={"pay_with": "groq"}).json()["pays"] == "own"
    assert c.post(f"{url}/resume").status_code == 200


@pytest.mark.parametrize("fails_at", ["artifacts", "database"])
def test_a_restore_that_fails_halfway_changes_nothing(ready, worker, service, monkeypatch, fails_at):
    import os

    from anchorty.server import releases

    c, url = ready
    c.post(f"{url}/files", params={"replaces": "leave_policy.txt"}, files={"file": ("leave_policy.txt", LEAVE.replace("24 days", "27 days").encode())})
    c.post(f"{url}/resume")
    drain(worker)
    agent = service.db.owner(url.rsplit("/", 1)[-1])
    root = service.workspace(agent).root

    def everything() -> dict:
        return {str(p.relative_to(root)): p.read_bytes() for d in ("documents", "artifacts") for p in sorted((root / d).rglob("*")) if p.is_file()}

    before, real = everything(), os.replace

    def broken(src, dst):  # noqa: ANN001, ANN202
        if str(src).endswith("artifacts.new"):
            raise OSError("disk trouble")
        return real(src, dst)

    if fails_at == "artifacts":
        monkeypatch.setattr(releases.os, "replace", broken)
    else:
        monkeypatch.setattr(service.db, "set_release", lambda *_: (_ for _ in ()).throw(OSError("locked")))
    with pytest.raises(OSError):
        releases.restore(service, agent, 1)
    monkeypatch.undo()
    assert everything() == before and not list(root.glob("*.new")) and not list(root.glob("*.old"))
    assert c.get(url).json()["version"] == 2
    assert c.post(f"{url}/versions/1/restore").json()["version"] == 1


def test_progress_starts_afresh_with_a_retest_but_not_with_a_resume(ready, worker, service):
    c, url = ready
    assert c.get(url).json()["progress"]["questions"]["results"]
    c.post(f"{url}/corrections", json={"question": "Will I get a bonus this year?", "kind": "decline"})
    c.post(f"{url}/resume")
    p = c.get(url).json()["progress"]
    assert (p["phase"], p["questions"], p["scores"]) == (None, None, [])
    aid = url.rsplit("/", 1)[-1]
    service.store.add_event(None, "x", "x", data={"type": "question", "done": 1, "total": 20, "case_id": "A1", "question": "q", "passed": True}, agent_id=aid)
    for stage in ("paused", "building"):
        service.announce(aid, stage)
    assert c.get(url).json()["progress"]["questions"]["done"] == 1
    drain(worker)
    assert c.get(url).json()["progress"]["questions"]["total"] >= 20
