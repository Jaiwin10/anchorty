"""The queue hands each job to one worker, and nothing is lost when a worker, a key or an allowance disappears."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest
from hosted import drain

from anchorty.llm.base import LLMUnavailableError
from anchorty.server.worker import Worker


@pytest.fixture
def user(service):  # noqa: ANN001, ANN201
    return service.db.create_guest(24)


def _start(service, agent_id: str) -> None:  # noqa: ANN001
    assert service.db.begin(agent_id, ("collecting",), "reading", "prepare")


def _fails(message: str):  # noqa: ANN202
    def boom(_m, _model):  # noqa: ANN001, ANN202
        raise LLMUnavailableError(message)

    return boom


def test_unattended_agent_goes_from_files_to_ready(service, worker, user, new_agent):
    aid = new_agent(user)
    _start(service, aid)
    assert not service.db.begin(aid, ("collecting",), "reading", "prepare")  # double click
    drain(worker)
    agent = service.db.agent(aid, user["id"])
    assert agent["stage"] == "ready" and agent["final_score"] is not None
    stages = [e["data"]["stage"] for e in service.store.list_events(agent_id=aid, limit=5000) if e["data"].get("type") == "status"]
    assert stages == ["checking", "building", "ready"]


def test_attended_agent_waits_for_answers_and_for_approval(service, worker, user, new_agent):
    aid = new_agent(user, unattended=False)
    _start(service, aid)
    drain(worker)
    assert service.db.owner(aid)["stage"] == "questions"
    assert service.db.begin(aid, ("questions",), "checking", "requirements", {"answers": {"q1": "Yes, include seafarers"}})
    drain(worker)
    assert service.db.owner(aid)["stage"] == "review"
    prompts = [c["prompt"] for c in service.clients.fake.calls]
    assert any("Yes, include seafarers" in p for p in prompts)


def test_two_workers_never_take_the_same_job(service, user, new_agent):
    ids = [new_agent(user) for _ in range(6)]
    for i in ids:
        _start(service, i)
    got, gate = [], threading.Barrier(8)

    def grab(n: int) -> None:
        gate.wait()
        while job := service.db.claim_job(f"w{n}", ("prepare",)):
            got.append(job["agent_id"])

    threads = [threading.Thread(target=grab, args=(n,)) for n in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(got) == sorted(ids)


def test_one_build_at_a_time_per_person(service, user, new_agent):
    other = service.db.create_guest(24)
    mine, second, theirs = new_agent(user), new_agent(user), new_agent(other)
    for i in (mine, second, theirs):
        assert service.db.begin(i, ("collecting",), "building", "build")
    first = service.db.claim_job("w1", ("build",))
    assert first["agent_id"] == mine
    assert service.db.claim_job("w2", ("build",))["agent_id"] == theirs
    assert service.db.claim_job("w3", ("build",)) is None
    assert service.db.finish(first, "w1", "ready")
    assert service.db.claim_job("w3", ("build",))["agent_id"] == second


def test_job_of_a_dead_worker_is_taken_over_and_the_ghost_cannot_interfere(service, user, new_agent):
    aid = new_agent(user)
    _start(service, aid)
    ghost = service.db.claim_job("ghost", ("prepare",))
    assert service.db.claim_job("w2", ("prepare",)) is None
    service.db._run("UPDATE jobs SET lease_until=? WHERE id=?", time.time() - 1, ghost["id"])
    taken = service.db.claim_job("w2", ("prepare",))
    assert taken["id"] == ghost["id"] and taken["attempts"] == 2
    assert not service.db.renew_lease(ghost["id"], "ghost") and not service.db.may_continue(ghost["id"], "ghost")
    assert not service.db.finish(ghost, "ghost", "failed")
    assert service.db.owner(aid)["stage"] == "reading"


def test_a_job_that_keeps_killing_workers_is_given_up(service, worker, user, new_agent):
    aid = new_agent(user)
    _start(service, aid)
    service.db._run("UPDATE jobs SET attempts=5")
    drain(worker)
    assert service.db.owner(aid)["reason"] == {"code": "worker_lost"}


def test_used_up_allowance_pauses_with_a_time_and_continues_by_itself(service, worker, user, new_agent):
    aid = new_agent(user)
    service.clients.fake.routes.insert(0, ("impartial grader", _fails("tokens per day (TPD). Please try again in 6m3s.")))
    _start(service, aid)
    drain(worker)
    agent = service.db.owner(aid)
    assert agent["stage"] == "paused" and agent["reason"]["code"] == "allowance_used_up"
    assert 380 < agent["reason"]["retry_at"] - time.time() < 400
    assert not worker.step()  # not due yet

    service.clients.fake.routes.pop(0)
    before = len(service.clients.fake.calls)
    assert service.db.run_now(aid)
    drain(worker)
    assert service.db.owner(aid)["stage"] == "ready"
    assert not any("writing test questions" in c["prompt"] for c in service.clients.fake.calls[before:])


def test_refused_key_pauses_until_the_owner_acts(service, worker, user, new_agent):
    aid = new_agent(user)
    service.clients.fake.routes.insert(0, ("agent architect", _fails("Groq rejected the API key (401): nope")))
    _start(service, aid)
    drain(worker)
    assert service.db.owner(aid)["reason"] == {"code": "key_refused", "provider": "groq", "retry_at": None}
    assert service.db.keys(user["id"])[0]["status"] == "refused" and service.db.active_job(aid) is None


def test_deleted_key_pauses_the_build(service, worker, user, new_agent):
    aid = new_agent(user)
    _start(service, aid)
    service.db.delete_key(user["id"], "groq")
    drain(worker)
    assert service.db.owner(aid)["reason"]["code"] == "key_missing"


def test_too_little_material_fails_with_a_reason(service, worker, user, new_agent):
    aid = new_agent(user)
    for p in (Path(service.db.owner(aid)["root_dir"]) / "documents").iterdir():
        p.unlink()
    (Path(service.db.owner(aid)["root_dir"]) / "documents" / "empty.txt").write_text("")
    _start(service, aid)
    drain(worker)
    agent = service.db.owner(aid)
    assert agent["stage"] == "failed" and agent["reason"] == {"code": "no_readable_files"}


def _while_answering(service, act) -> None:  # noqa: ANN001
    """Run `act` once, in the middle of the first test pass."""
    fake, fired = service.clients.fake, []
    answer = dict(fake.routes)["## Output contract"]

    def hook(m, model):  # noqa: ANN001, ANN202
        if not fired:
            fired.append(1)
            act()
            time.sleep(1.1)  # the stop flag is looked up at most once a second
        return answer(m, model)

    fake.routes.insert(0, ("## Output contract", hook))


def test_stopping_and_resuming(service, worker, user, new_agent):
    aid = new_agent(user)
    _while_answering(service, lambda: service.db.cancel_job(aid))
    _start(service, aid)
    drain(worker)
    assert service.db.owner(aid)["reason"] == {"code": "stopped_by_user"}
    last = service.db.last_job(aid)
    assert service.db.begin(aid, ("stopped",), "building", last["kind"], last["payload"])
    drain(worker)
    assert service.db.owner(aid)["stage"] == "ready"


def test_deleting_an_agent_mid_build_leaves_nothing_behind(service, worker, user, new_agent):
    aid = new_agent(user)
    root = Path(service.db.owner(aid)["root_dir"])
    _while_answering(service, lambda: service.delete_agent(aid, root))
    _start(service, aid)
    drain(worker)
    assert not root.exists() and service.store.get_agent(aid) is None and service.db.active_job(aid) is None
    assert service.store.list_events(agent_id=aid) == []


def test_guest_work_is_removed_after_its_time(service, new_agent):
    guest, member = service.db.create_guest(-1), service.db.create_guest(24)
    gone, kept = new_agent(guest), new_agent(member)
    root = Path(service.db.owner(gone)["root_dir"])
    service.tidy()
    assert service.db.owner(gone) is None and not root.exists() and service.db.user(guest["id"]) is None
    assert service.db.owner(kept) and service.db.keys(guest["id"]) == []


def test_worker_threads_keep_short_jobs_moving_while_builds_run(service, user, new_agent):
    w = Worker(service, poll_s=0.01)
    t = threading.Thread(target=w.run, daemon=True)
    t.start()
    try:
        ids = [new_agent(user) for _ in range(2)]
        for i in ids:
            _start(service, i)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and {service.db.owner(i)["stage"] for i in ids} != {"ready"}:
            time.sleep(0.05)
        assert {service.db.owner(i)["stage"] for i in ids} == {"ready"}
    finally:
        w.stop()
        t.join(5)
