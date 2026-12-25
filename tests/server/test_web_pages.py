"""Web pages as files: fetched safely, watched daily, and never allowed to make a shared agent worse on their own."""

from __future__ import annotations

import io
from types import SimpleNamespace

import httpx
import pytest
from conftest import LEAVE
from hosted import drain
from test_api import _code, app, browser  # noqa: F401 - fixtures
from test_share import ON, owner  # noqa: F401 - fixtures

from anchorty.document_processing import ocr
from anchorty.server import fetch as fetching
from anchorty.server import files, pages
from anchorty.server.errors import ApiError

PUBLIC = ["93.184.216.34"]


def _html(text: str, extra: str = "") -> bytes:
    body = "".join(f"<p>{p}</p>" for p in text.split("\n\n"))
    return f"<html><head><title>Rules</title></head><body><nav>Menu {extra}</nav><main>{body}</main></body></html>".encode()


def _web(answers: dict) -> httpx.MockTransport:
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.host == PUBLIC[0], "must connect to the address that was checked"
        return answers[(req.headers["host"], req.url.path)]

    return httpx.MockTransport(handler)


def _ok(data: bytes = b"<p>hi</p>", kind: str = "text/html; charset=utf-8") -> httpx.Response:
    return httpx.Response(200, content=data, headers={"content-type": kind})


@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.0.0.5", "172.16.3.4", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1", "::1", "fe80::1", "fc00::1",
    "::ffff:127.0.0.1", "::ffff:10.0.0.1", "64:ff9b::a9fe:a9fe", "2002:7f00:1::",
])
def test_private_addresses_are_never_contacted(address):
    never = httpx.MockTransport(lambda _r: pytest.fail("contacted"))
    for answers in ([address], [*PUBLIC, address]):
        with pytest.raises(ApiError) as e:
            fetching.fetch("https://looks-fine.example/", resolve=lambda _h, _p, a=answers: a, transport=never)
        assert e.value.code == "bad_address"


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://a.example/x", "http://a.example:22/", "http://user:pw@a.example/", "gopher://x", "https://", "http://a.example:99999/", "javascript:alert(1)"])
def test_only_ordinary_web_addresses(url):
    with pytest.raises(ApiError, match="not the address"):
        fetching.fetch(url, resolve=lambda *_: PUBLIC, transport=_web({}))


def test_redirects_are_followed_but_checked_again():
    def resolve(host: str, _port: int) -> list[str]:
        return ["169.254.169.254"] if host == "inside.example" else PUBLIC

    web = _web({("a.example", "/old"): httpx.Response(301, headers={"location": "https://www.b.example/new.html"}), ("www.b.example", "/new.html"): _ok(),
                ("a.example", "/trap"): httpx.Response(302, headers={"location": "http://inside.example/latest/meta-data"}),
                ("a.example", "/loop"): httpx.Response(302, headers={"location": "/loop"})})
    got = fetching.fetch("a.example/old", resolve, web)
    assert (got.url, got.name) == ("https://www.b.example/new.html", "b.example-new.html")
    for path, code in (("trap", "bad_address"), ("loop", "page_unreachable")):
        with pytest.raises(ApiError) as e:
            fetching.fetch(f"https://a.example/{path}", resolve, web)
        assert e.value.code == code


@pytest.mark.parametrize(("answer", "code"), [
    (httpx.Response(404), "page_gone"), (httpx.Response(403), "page_refused"), (_ok(b"x", "application/zip"), "wrong_type"), (_ok(b"x" * (fetching.MAX_BYTES + 1)), "too_large")])
def test_unusable_answers_have_a_reason(answer, code):
    with pytest.raises(ApiError) as e:
        fetching.fetch("https://a.example/", lambda *_: PUBLIC, _web({("a.example", "/"): answer}))
    assert e.value.code == code


@pytest.fixture
def site(monkeypatch):  # noqa: ANN001, ANN201
    """A website whose pages the test can change."""
    now: dict[str, bytes | str] = {}

    def fake(url: str) -> fetching.Fetched:
        got = now.get(url)
        if got is None or isinstance(got, str):
            raise ApiError(422, got or "page_gone", "no")
        return fetching.Fetched(url, "site.example-leave.html", got)

    monkeypatch.setattr(pages, "fetch", fake)
    return now


URL = "https://site.example/leave"


@pytest.fixture
def web_agent(owner, site, worker):  # noqa: ANN001, ANN201, F811
    """A tested agent whose leave policy is a web page."""
    c, url = owner
    site[URL] = _html(LEAVE)
    added = c.post(f"{url}/pages", json={"url": URL, "replaces": "leave_policy.txt"}).json()
    assert added["kept"] and added["url"] == URL and added["name"] == "site.example-leave.html"
    c.post(f"{url}/resume")
    drain(worker)
    assert c.get(url).json()["version"] == 2
    return c, url


def _a_day_passes(service) -> int:  # noqa: ANN001
    service.db._run("UPDATE hosted_agents SET next_check=0")
    return pages.check_due(service)


def test_a_page_is_a_file_with_an_address(web_agent):
    c, url = web_agent
    assert {f["name"]: f["url"] for f in c.get(f"{url}/files").json()}["site.example-leave.html"] == URL
    said = c.post(f"{url}/chat", json={"text": "How many days of paid annual leave do shore staff receive per calendar year?"}).json()["message"]
    assert {"source": "site.example-leave.html", "url": URL}.items() <= said["citations"][0].items()
    assert _code(c.post(f"{url}/pages", json={"url": "https://site.example/missing"})) == (422, "page_gone")
    c.delete(f"{url}/files/site.example-leave.html")
    assert all(f["url"] is None for f in c.get(f"{url}/files").json())


def test_watched_page_that_changed_is_retested_by_itself(web_agent, site, service, worker):
    c, url = web_agent
    assert c.put(f"{url}/watch", json={"mode": "retest"}).json()["watch"] == "retest"
    assert pages.check_due(service) == 0  # tomorrow
    site[URL] = _html(LEAVE, extra="new advert")
    assert _a_day_passes(service) == 1 and c.get(url).json()["stage"] == "ready" and not c.get(url).json()["needs_retest"]
    site[URL] = _html(LEAVE.replace("24 days", "27 days"))
    _a_day_passes(service)
    assert c.get(url).json()["stage"] == "building"
    drain(worker)
    agent = c.get(url).json()
    assert (agent["stage"], agent["version"], agent["reason"]) == ("ready", 3, None)
    assert "27" in c.post(f"{url}/chat", json={"text": "How many days of paid annual leave do shore staff receive per calendar year?"}).json()["message"]["text"]
    assert "24 days" in (service.workspace(service.db.owner(url.rsplit("/", 1)[-1])).root / "releases" / "2" / "documents" / "site.example-leave.html").read_text()


def test_an_automatic_retest_never_replaces_a_better_version(web_agent, site, service, worker):
    c, url = web_agent
    slug = c.put(f"{url}/share", json=ON).json()["slug"]
    c.put(f"{url}/watch", json={"mode": "retest"})
    before = c.get(f"/api/v1/public/{slug}").json()
    service.db._run("UPDATE agent_releases SET verdict='ready'")
    site[URL] = _html(LEAVE.replace("24 days", "27 days"))
    _a_day_passes(service)
    drain(worker)
    agent = c.get(url).json()
    assert agent["version"] == 2 and agent["reason"] == {"code": "new_version_held_back", "version": 3} and agent["stage"] == "ready"
    assert c.get(f"/api/v1/public/{slug}").json()["version"] == before["version"]
    assert c.post(f"{url}/versions/3/restore").json()["version"] == 3  # the owner may still want it


def test_notify_only_says_so_and_a_vanished_page_changes_nothing(web_agent, site, service):
    c, url = web_agent
    c.put(f"{url}/watch", json={"mode": "notify"})
    site[URL] = "page_refused"
    _a_day_passes(service)
    assert c.get(url).json()["needs_retest"] is False
    del site[URL]
    assert c.post(f"{url}/pages/check").json() == {"changed": [], "gone": ["site.example-leave.html"], "failed": []}
    assert c.get(url).json()["needs_retest"] is False
    site[URL] = _html(LEAVE.replace("24 days", "27 days"))
    _a_day_passes(service)
    agent = c.get(url).json()
    assert agent["needs_retest"] is True and agent["stage"] == "ready"


def test_automatic_retests_need_the_owners_own_key(web_agent, service):
    c, url = web_agent
    service.db._run("UPDATE hosted_agents SET funding='pool'")
    assert _code(c.put(f"{url}/watch", json={"mode": "retest"})) == (402, "key_needed")
    assert c.put(f"{url}/watch", json={"mode": "notify"}).status_code == 200


def test_a_photo_can_be_a_file(owner, service, worker):  # noqa: F811
    from tests.unit.test_html_and_scans import RULE, _picture


    if not ocr.available():
        pytest.skip("rapidocr is not installed")
    c, url = owner
    added = c.post(f"{url}/files", files={"file": ("notice.png", _picture(["Notice board", RULE.replace("24", "26")]))}).json()
    assert added["status"] == "ok" and added["scanned_pages"] == 1 and added["kept"]
    c.post(f"{url}/resume")
    drain(worker)
    [photo] = [f for f in c.get(f"{url}/files").json() if f["name"] == "notice.png"]
    assert photo["scanned_pages"] == 0 and photo["characters"] > 40
    assert c.get(url).json()["version"] == 2
    root = service.workspace(service.db.owner(url.rsplit("/", 1)[-1])).root
    assert list((root / "releases" / "2" / "documents" / ".ocr").iterdir())


def test_a_failed_update_keeps_the_old_page(web_agent, site, service, monkeypatch):
    c, url = web_agent
    folder = service.workspace(service.db.owner(url.rsplit("/", 1)[-1])).documents_dir
    before = (folder / "site.example-leave.html").read_bytes()
    site[URL] = _html(LEAVE.replace("24 days", "27 days"))

    def full(*_a) -> None:  # noqa: ANN002
        raise OSError("disk full")

    monkeypatch.setattr(files.os, "replace", full)
    assert pages.check(service, service.db.owner(url.rsplit("/", 1)[-1])) == {"changed": [], "gone": [], "failed": ["site.example-leave.html"]}
    monkeypatch.undo()
    assert (folder / "site.example-leave.html").read_bytes() == before and files.web_pages(folder)["site.example-leave.html"]["url"] == URL


def test_a_page_removed_during_the_check_stays_removed(web_agent, service, monkeypatch):
    c, url = web_agent
    agent = service.db.owner(url.rsplit("/", 1)[-1])

    def owner_removes_it_meanwhile(u: str) -> fetching.Fetched:
        assert c.delete(f"{url}/files/site.example-leave.html").status_code == 204
        return fetching.Fetched(u, "site.example-leave.html", _html(LEAVE.replace("24 days", "27 days")))

    monkeypatch.setattr(pages, "fetch", owner_removes_it_meanwhile)
    assert pages.check(service, agent) == {"changed": [], "gone": [], "failed": []}
    assert "site.example-leave.html" not in [f["name"] for f in c.get(f"{url}/files").json()]


def test_adding_and_removing_at_once_loses_no_address(owner, site, service):  # noqa: F811
    import threading

    c, url = owner
    for i in range(6):
        site[f"https://site.example/{i}"] = _html(f"Page number {i} has some words of its own to read.")
    site["https://site.example/keep"] = _html("This page stays and must keep its address in the list.")
    names = [c.post(f"{url}/pages", json={"url": f"https://site.example/{i}"}).json()["name"] for i in range(6)]
    jobs = [threading.Thread(target=lambda n=n: c.delete(f"{url}/files/{n}")) for n in names]
    jobs.append(threading.Thread(target=lambda: c.post(f"{url}/pages", json={"url": "https://site.example/keep"})))
    [j.start() for j in jobs]
    [j.join() for j in jobs]
    assert [f["url"] for f in c.get(f"{url}/files").json() if f["url"]] == ["https://site.example/keep"]


def test_one_page_in_trouble_does_not_hide_the_change_of_another(web_agent, site, service, worker, monkeypatch):
    c, url = web_agent
    site["https://site.example/other"] = _html("The canteen opens at eight and closes at three in the afternoon.")
    c.post(f"{url}/pages", json={"url": "https://site.example/other"})
    c.post(f"{url}/resume")
    drain(worker)
    c.put(f"{url}/watch", json={"mode": "retest"})
    site[URL] = _html(LEAVE.replace("24 days", "27 days"))
    usual = pages.fetch

    def strange(u: str) -> fetching.Fetched:
        if u.endswith("other"):
            raise RuntimeError("something nobody thought of")
        return usual(u)

    monkeypatch.setattr(pages, "fetch", strange)
    service.db._run("UPDATE hosted_agents SET next_check=1")
    assert pages.check_due(service) == 1
    assert c.get(url).json()["stage"] == "building"


@pytest.mark.parametrize("answer", ["page_refused", "page_unreachable", b"<html><body><img src='menu.png'></body></html>"])
def test_a_page_that_cannot_be_checked_is_named_and_kept(web_agent, site, service, answer):
    _, url = web_agent
    agent = service.db.owner(url.rsplit("/", 1)[-1])
    page = service.workspace(agent).documents_dir / "site.example-leave.html"
    before, site[URL] = page.read_bytes(), answer
    assert pages.check(service, agent) == {"changed": [], "gone": [], "failed": ["site.example-leave.html"]}
    assert page.read_bytes() == before


def test_test_results_name_the_address_of_a_web_page(web_agent):
    c, url = web_agent
    cited = [x for q in c.get(f"{url}/results").json()["questions"] for x in q["citations"]]
    assert {x["url"] for x in cited if x["source"] == "site.example-leave.html"} == {URL}
    assert {x["url"] for x in cited if x["source"] != "site.example-leave.html"} <= {None}


def test_a_vanished_page_is_announced_once(web_agent, site, service):
    c, url = web_agent
    aid = url.rsplit("/", 1)[-1]
    c.put(f"{url}/watch", json={"mode": "notify"})

    def told() -> int:
        _a_day_passes(service)
        return sum((e.get("data") or {}).get("type") == "pages_changed" for e in service.store.next_events(aid, 0, 10_000))

    def gone() -> list[bool]:
        return [f["gone"] for f in c.get(f"{url}/files").json() if f["url"]]

    before = site.pop(URL)
    assert [told(), told(), told()] == [1, 1, 1] and gone() == [True]
    assert c.post(f"{url}/pages/check").json()["gone"] == ["site.example-leave.html"]  # still said to whoever asks
    site[URL] = before
    assert told() == 1 and gone() == [False] and c.get(url).json()["needs_retest"] is False
    del site[URL]
    assert told() == 2


PAGE = "site.example-leave.html"


@pytest.fixture
def days(web_agent, site, service, monkeypatch):  # noqa: ANN001, ANN201, F811
    """Look at the page some days later, and get what its owner was told so far and what the file list says."""
    c, url = web_agent
    aid, now = url.rsplit("/", 1)[-1], {"t": 1_800_000_000.0}
    monkeypatch.setattr(pages, "time", SimpleNamespace(time=lambda: now["t"]))

    def look(answer: object, later: float = 1) -> tuple[int, int, bool, float | None]:
        now["t"] += later * 86400
        site[URL] = answer
        pages.check(service, service.db.owner(aid))
        told = [e["data"] for e in service.store.next_events(aid, 0, 10_000) if (e.get("data") or {}).get("type") == "pages_changed"]
        row = next(f for f in c.get(f"{url}/files").json() if f["url"])
        day = row["unread_since"] and round((now["t"] - row["unread_since"]) / 86400)
        return sum(PAGE in t["unreadable"] for t in told), sum(PAGE in t["gone"] for t in told), row["gone"], day

    return look


def test_a_page_that_stays_unreadable_is_announced_once(days):
    fine = _html(LEAVE)
    assert [days("page_refused") for _ in range(6)] == [(0, 0, False, 0), (0, 0, False, 1), (0, 0, False, 2), (1, 0, False, 3), (1, 0, False, 4), (1, 0, False, 5)]
    assert days(fine) == (1, 0, False, None)
    assert [days("page_refused")[0] for _ in range(4)] == [1, 1, 1, 2]  # a new silence is news again


def test_only_days_in_a_row_count(days):
    assert days("page_refused") == (0, 0, False, 0)
    assert days("page_gone") == (0, 1, True, None)  # gone is something else, and ends the silence
    assert days("page_refused", later=14) == (0, 1, True, 0)
    assert days("page_refused", later=7) == (0, 1, True, 0)  # nobody looked for a week


def test_a_page_that_answers_again_is_not_gone_even_if_it_is_empty(days):
    empty = b"<html><body><img src=x></body></html>"
    assert days("page_gone") == (0, 1, True, None)
    assert days(empty) == (0, 1, False, 0)
    assert days("page_gone") == (0, 2, True, None)


def test_what_could_not_be_told_is_told_the_next_day(days, service, monkeypatch):
    stored = service.store.add_event

    def locked(*_a, **_k) -> None:  # noqa: ANN002, ANN003
        raise OSError("locked")

    monkeypatch.setattr(service.store, "add_event", locked)
    assert days("page_gone") == (0, 0, True, None)
    assert [days("page_refused")[0] for _ in range(4)] == [0, 0, 0, 0]
    monkeypatch.setattr(service.store, "add_event", stored)
    assert days("page_refused")[:2] == (1, 0)
    assert days("page_gone")[:2] == (1, 1)


def test_two_looks_at_once_tell_it_once(days, service, monkeypatch):
    stored, nested = service.store.add_event, []

    def slow(*a, **k) -> None:  # noqa: ANN002, ANN003
        if not nested:  # another look starts while this one is about to tell
            nested.append(1)
            days("page_gone", later=0)
        stored(*a, **k)

    monkeypatch.setattr(service.store, "add_event", slow)
    assert days("page_gone")[1] == 1 and nested


def test_a_page_that_came_back_before_it_was_told_is_not_called_gone(days, monkeypatch):
    tell, nested = pages._tell, []

    def late(*a) -> None:  # noqa: ANN002
        if not nested:  # the page answers another look before this one gets to tell
            nested.append(1)
            days(_html(LEAVE), later=0)
        tell(*a)

    monkeypatch.setattr(pages, "_tell", late)
    assert days("page_gone")[1:3] == (0, False)
    assert days("page_gone")[1:3] == (1, True)


def _pdf(text: str = "", picture: str = "", stamp: str = "", under: str = "", cover: bool = False) -> bytes:
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas

    buf = io.BytesIO()
    c = Canvas(buf)
    c.setSubject(stamp)  # as if the website made the file anew for every visitor
    if cover:
        c.drawImage(ImageReader(Image.new("RGB", (600, 850), "navy")), 0, 0, 595, 842)
        c.showPage()
    if picture:
        c.drawImage(ImageReader(Image.new("RGB", (600, 850), picture)), 0, 0, 595, 842)
        c.drawString(230, 8, under)
    for i, line in enumerate(text.split("\n")):
        c.drawString(60, 780 - 20 * i, line)
    c.save()
    return buf.getvalue()


@pytest.fixture
def watched_pdf(web_agent, service, monkeypatch):  # noqa: ANN001, ANN201, F811
    c, url = web_agent
    aid, now = url.rsplit("/", 1)[-1], {"data": b""}
    monkeypatch.setattr(pages, "fetch", lambda u: fetching.Fetched(u, "rules.pdf", now["data"]))

    def look(data: bytes, add: bool = False) -> tuple[dict, bytes]:
        now["data"] = data
        found = pages.add_page(service, service.db.owner(aid), "https://site.example/rules.pdf") if add else pages.check(service, service.db.owner(aid))
        return found, (service.workspace(service.db.owner(aid)).documents_dir / "rules.pdf").read_bytes()

    c.delete(f"{url}/files/{PAGE}")
    return look


def test_a_text_that_gave_way_to_a_picture_is_kept(watched_pdf):
    good = _pdf("Shore staff get 24 days of paid annual leave, and up to five of them can be carried over.")
    watched_pdf(good, add=True)
    for worse in (_pdf(), _pdf(picture="white"), _pdf(picture="white", under="Scanned with CamScanner")):
        assert watched_pdf(worse) == ({"changed": [], "gone": [], "failed": ["rules.pdf"]}, good)


@pytest.mark.parametrize("readable", [True, False])
def test_a_picture_that_was_always_there_holds_nothing_up(watched_pdf, monkeypatch, readable):
    monkeypatch.setattr(ocr, "available", lambda: readable)
    rule = "Shore staff get 24 days of paid annual leave.\n"
    watched_pdf(_pdf(rule * 4, cover=True), add=True)
    assert watched_pdf(_pdf(rule, cover=True))[0]["changed"] == ["rules.pdf"]
    assert watched_pdf(_pdf(picture="white"))[0]["failed"] == ["rules.pdf"]  # as many pictures as before, but the text is gone


@pytest.mark.skipif(not ocr.available(), reason="rapidocr is not installed")
def test_a_watched_scan_counts_by_what_one_sees(watched_pdf):
    first, new, stamped = _pdf(picture="white", stamp="Monday"), _pdf(picture="gray", stamp="Wednesday"), _pdf("June 2026", picture="gray")
    same, changed, unreadable = ({"changed": c, "gone": [], "failed": f} for c, f in (([], []), (["rules.pdf"], []), ([], ["rules.pdf"])))
    assert watched_pdf(first, add=True)[0]["kept"] is True
    assert watched_pdf(_pdf(picture="white", stamp="Tuesday")) == (same, first)  # made anew for every visitor, but the same scan
    assert watched_pdf(new) == (changed, new)
    assert watched_pdf(b"") == watched_pdf(new[:200]) == watched_pdf(b"<html>Please sign in</html>") == (unreadable, new)
    assert watched_pdf(stamped) == (changed, stamped)  # a few letters on a scan do not make it a text


def test_a_shorter_version_with_an_empty_page_is_a_change(watched_pdf):
    from reportlab.pdfgen.canvas import Canvas

    buf = io.BytesIO()
    c = Canvas(buf)
    c.drawString(60, 780, "Shore staff get 27 days of leave.")
    c.showPage()
    c.showPage()
    c.save()
    watched_pdf(_pdf("Shore staff get 24 days of paid annual leave, and here follow many more rules about it."), add=True)
    assert watched_pdf(buf.getvalue())[0]["changed"] == ["rules.pdf"]


def test_pictures_do_not_count_where_nobody_can_read_them(watched_pdf, monkeypatch):
    text = "Shore staff get 24 days of paid annual leave."
    watched_pdf(first := _pdf(text, picture="white"), add=True)
    monkeypatch.setattr(ocr, "available", lambda: False)
    assert watched_pdf(_pdf(text, picture="gray")) == ({"changed": [], "gone": [], "failed": []}, first)
    monkeypatch.undo()


@pytest.mark.skipif(not ocr.available(), reason="rapidocr is not installed")
def test_a_scan_that_did_not_change_is_never_called_unreadable(watched_pdf, monkeypatch):
    watched_pdf(scan := _pdf(picture="white"), add=True)
    monkeypatch.setattr(ocr, "available", lambda: False)
    assert watched_pdf(scan) == ({"changed": [], "gone": [], "failed": []}, scan)


@pytest.mark.skipif(not ocr.available(), reason="rapidocr is not installed")
def test_scans_that_are_still_waiting_can_be_read_by_another_retest(owner, service, monkeypatch):  # noqa: F811
    c, url = owner
    assert _code(c.post(f"{url}/resume")) == (409, "nothing_changed")
    folder = service.workspace(service.db.owner(url.rsplit("/", 1)[-1])).documents_dir
    (folder / "scan.pdf").write_bytes(scan := _pdf(picture="white"))
    assert files.scans_waiting(folder)
    waiting = next(f for f in c.get(f"{url}/files").json() if f["name"] == "scan.pdf")
    assert (waiting["status"], waiting["scanned_pages"]) == ("ok", 1)
    ocr._save(ocr._cache(folder, ocr.sha256_bytes(scan)), {-1: ""})  # it was tried, and could not be read
    tried = next(f for f in c.get(f"{url}/files").json() if f["name"] == "scan.pdf")
    assert (tried["problem"], tried["scanned_pages"], tried["failed_pages"]) == ("no_readable_text", 0, 1)
    assert _code(c.post(f"{url}/resume")) == (409, "nothing_changed")
    ocr.forget(folder, scan)
    assert c.post(f"{url}/resume").status_code == 200


def test_an_older_download_never_replaces_a_newer_one(web_agent, site, service, monkeypatch):
    c, url = web_agent
    aid, old, new = url.rsplit("/", 1)[-1], site[URL], _html(LEAVE.replace("24 days", "27 days"))
    usual, nested = pages.fetch, []

    def slow(u: str) -> fetching.Fetched:
        got = usual(u)
        if not nested:  # while this look still holds the old page, another one finds and saves the new one
            nested.append(1)
            site[URL] = new
            assert pages.check(service, service.db.owner(aid))["changed"] == [PAGE]
        return got

    monkeypatch.setattr(pages, "fetch", slow)
    site[URL] = old
    assert pages.check(service, service.db.owner(aid))["changed"] == []
    assert (service.workspace(service.db.owner(aid)).documents_dir / PAGE).read_bytes() == new


def test_a_better_reader_is_not_a_change(web_agent, site, service, monkeypatch):
    c, url = web_agent
    plain = files.load_bytes

    def better(name: str, data: bytes):  # noqa: ANN202
        doc = plain(name, data)
        for page in doc.pages:
            page.text = page.text.upper()
        return doc

    monkeypatch.setattr(files, "load_bytes", better)
    assert pages.check(service, service.db.owner(url.rsplit("/", 1)[-1]))["changed"] == []
    site[URL] = _html(LEAVE.replace("24 days", "27 days"))
    assert pages.check(service, service.db.owner(url.rsplit("/", 1)[-1]))["changed"] == [PAGE]


def test_a_change_during_the_last_seconds_of_a_build_still_needs_a_retest(web_agent, site, service, monkeypatch):
    c, url = web_agent
    aid, renew = url.rsplit("/", 1)[-1], files.renew_page

    def meanwhile(*a) -> bool:  # noqa: ANN002
        service.db._run("UPDATE hosted_agents SET files_changed=0 WHERE agent_id=?", aid)
        return renew(*a)

    monkeypatch.setattr(files, "renew_page", meanwhile)
    site[URL] = _html(LEAVE.replace("24 days", "27 days"))
    pages.check(service, service.db.owner(aid))
    assert c.get(url).json()["needs_retest"] is True


def test_nothing_is_told_about_a_file_its_owner_removed_meanwhile(web_agent, site, service, monkeypatch):
    c, url = web_agent
    aid = url.rsplit("/", 1)[-1]

    def removed_meanwhile(_url: str) -> fetching.Fetched:
        assert c.delete(f"{url}/files/{PAGE}").status_code == 204
        raise ApiError(422, "page_gone", "no")

    monkeypatch.setattr(pages, "fetch", removed_meanwhile)
    pages.check(service, service.db.owner(aid))
    assert not [e for e in service.store.next_events(aid, 0, 10_000) if (e.get("data") or {}).get("type") == "pages_changed"]


def test_a_change_is_kept_even_if_telling_about_it_fails(web_agent, site, service, monkeypatch):
    c, url = web_agent
    site[URL] = _html(LEAVE.replace("24 days", "27 days"))

    def broken(*_a, **_k) -> None:  # noqa: ANN002, ANN003
        raise OSError("disk full")

    monkeypatch.setattr(service.store, "add_event", broken)
    assert pages.check(service, service.db.owner(url.rsplit("/", 1)[-1]))["changed"] == ["site.example-leave.html"]
    assert c.get(url).json()["needs_retest"] is True


def test_an_encoding_only_the_server_names_is_kept(monkeypatch):
    page = "<p>24 дня отпуска</p>".encode("cp1251")
    answer = httpx.Response(200, content=page, headers={"content-type": "text/html; charset=windows-1251"})
    got = fetching.fetch("https://site.example/leave", resolve=lambda *_a: ["93.184.216.34"], transport=httpx.MockTransport(lambda _r: answer))
    assert "24 дня отпуска" in got.data.decode()
