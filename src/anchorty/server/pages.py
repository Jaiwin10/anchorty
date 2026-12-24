"""Web pages as an agent's files, and keeping an eye on them.

With watching on, each page is looked at once a day. If its text changed, the new text replaces the old file and the owner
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
MAX_CHECKS = 25  # agents looked at in one round; the rest wait for the next one, five minutes later


def add_page(service: Service, agent: dict, url: str, replaces: str = "") -> dict:
    page = fetch(url)
    return files.add_file(service.workspace(agent).documents_dir, page.name, page.data, service.config, replaces, url=page.url)


def check(service: Service, agent: dict) -> dict:
    """Look at every page of one agent. Returns the names of changed and vanished files."""
    folder: Path = service.workspace(agent).documents_dir
    known = files.web_pages(folder)
    changed, gone = [], []
    for name, page in known.items():
        try:
            now = fetch(page["url"])
        except ApiError as exc:
            if exc.code == "page_gone":
                gone.append(name)
            continue  # a website that is down for a day is not a change
        digest = files.text_hash(name, now.data)
        page["checked_at"] = time.time()
        if digest == page["text"] or not files.load_bytes(name, now.data).ok:
            continue
        path = folder / name
        path.unlink(missing_ok=True)  # versions share the old file on disk, so it is replaced, not written over
        path.write_bytes(now.data)
        page["text"] = digest
        changed.append(name)
    files.save_web_pages(folder, known)
    if changed:
        service.db.mark_files_changed(agent["agent_id"])
    if changed or gone:
        service.store.add_event(None, "pages", f"{len(changed)} changed, {len(gone)} gone", data={"type": "pages_changed", "changed": changed, "gone": gone},
                                agent_id=agent["agent_id"])
    return {"changed": changed, "gone": gone}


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
