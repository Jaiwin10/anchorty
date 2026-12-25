"""Web pages as an agent's files, and keeping an eye on them.

With watching on, each page is looked at once a day. Only its text counts, so a new version of a scan goes unnoticed. If the text changed, the new text replaces the old file and the owner
sees that a retest is due, or the retest starts by itself. A retest nobody asked for never replaces a better version.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

from anchorty.server import files
from anchorty.server import service as sv
from anchorty.server.errors import ApiError
from anchorty.server.fetch import fetch
from anchorty.server.service import Service
from anchorty.utils.logging import get_logger

log = get_logger("server.pages")
CHECK_EVERY_S = 86400.0
PATIENCE_S = 2.5 * CHECK_EVERY_S  # the owner hears of a page that could not be read four days in a row
MAX_CHECKS = 25  # agents looked at in one round; the rest wait for the next one, five minutes later


def add_page(service: Service, agent: dict, url: str, replaces: str = "") -> dict:
    page = fetch(url)
    return files.add_file(service.workspace(agent).documents_dir, page.name, page.data, service.config, replaces, url=page.url)


def _note(folder: Path, name: str, **facts: object) -> bool:
    """`files.note_page`, but a note that cannot be written must not hide what happened to the other pages."""
    try:
        return files.note_page(folder, name, **facts)
    except OSError:
        log.exception("Could not write down %s for %s", facts, name)
        return False


def _silent_for_days(folder: Path, name: str) -> bool:
    """A website that is down for a day is no news, but one that stays silent is."""
    now, page = time.time(), files.web_pages(folder).get(name, {})
    since = page.get("unread_since")
    if since and now - page.get("unread_last", 0) <= 2 * CHECK_EVERY_S:
        _note(folder, name, unread_last=now)
        return now - since > PATIENCE_S
    _note(folder, name, unread_since=now, unread_last=now, unread_told=False)  # nobody looked in between, so this silence is a new one
    return False


def _tell(service: Service, agent_id: str, folder: Path, changed: list[str], gone: list[str], silent: list[str]) -> None:
    """Each thing once, and only if it still holds, also if two checks overlap: whoever makes the note first tells it, and takes it back if that fails."""
    gone = [n for n in gone if _note(folder, n, only_if="gone", gone_told=True)]
    silent = [n for n in silent if _note(folder, n, only_if="unread_since", unread_told=True)]
    if not (changed or gone or silent):
        return
    try:
        service.store.add_event(None, "pages", f"{len(changed)} changed, {len(gone)} gone, {len(silent)} silent", agent_id=agent_id,
                                data={"type": "pages_changed", "changed": changed, "gone": gone, "unreadable": silent})
    except Exception:  # the retest that a change needs is worth more than the message about it
        log.exception("Could not tell the owner of %s about their web pages", agent_id)
        for name in gone:
            _note(folder, name, gone_told=False)
        for name in silent:
            _note(folder, name, unread_told=False)


def check(service: Service, agent: dict) -> dict:
    """Look at every page of one agent. Returns the names of changed and vanished files, and of those that could not be checked or saved."""
    folder: Path = service.workspace(agent).documents_dir
    changed, gone, failed = [], [], []
    for name, page in files.web_pages(folder).items():
        if not (folder / name).is_file():
            continue
        try:
            before = (folder / name).read_bytes()
            now = fetch(page["url"])
            _note(folder, name, gone=False, gone_told=False)
            new = files.load_bytes(name, now.data)
            if new.text != files.load_bytes(name, before).text:  # both read alike, so that a better reader is no change
                if not new.ok:  # nothing to read on it any more: the old text is worth keeping
                    raise ApiError(422, "no_readable_text", "There is no text on this page any more.")
                service.db.mark_files_changed(agent["agent_id"])  # first: a retest too many is better than a change nobody hears of
                if files.renew_page(folder, name, page["url"], before, now.data):
                    service.db.mark_files_changed(agent["agent_id"])  # again: a build that ended in between has taken the mark away
                    changed.append(name)
            _note(folder, name, unread_since=None, unread_told=False)
        except ApiError as exc:
            if exc.code == "page_gone":
                gone.append(name)
                _note(folder, name, gone=True, unread_since=None, unread_told=False)
            else:
                failed.append(name)
        except Exception:  # the other pages still count, and what already changed must be told and tested
            log.exception("Checking %s of %s failed", name, agent["agent_id"])
            failed.append(name)
    _tell(service, agent["agent_id"], folder, changed, gone, [n for n in failed if _silent_for_days(folder, n)])
    return {"changed": changed, "gone": gone, "failed": failed}


def check_due(service: Service, stop: threading.Event | None = None) -> int:
    """One round over the agents whose pages have not been looked at for a day."""
    done = 0
    while done < MAX_CHECKS and not (stop and stop.is_set()):
        agent_id = service.db.claim_page_check(CHECK_EVERY_S)
        if agent_id is None:
            break
        done += 1
        agent = service.db.owner(agent_id)
        if agent is None:
            continue
        try:
            found = check(service, agent)
        except Exception:
            log.exception("Checking the web pages of %s failed", agent_id)
            continue
        if found["changed"] and agent["watch"] == "retest" and agent["funding"] == "own" and service.db.begin(agent_id, (sv.READY,), sv.BUILDING, "retest", {"auto": True}):
            service.announce(agent_id, sv.BUILDING)
    return done
