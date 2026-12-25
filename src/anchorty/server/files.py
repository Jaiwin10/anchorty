"""The files of an agent that is still being set up. Each is read on arrival, so a bad one is known at once."""

from __future__ import annotations

import fcntl
import os
import re
import shutil
import threading
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from anchorty.document_processing import ocr, pdf_text
from anchorty.document_processing.loaders import LoadedDocument, load_bytes, load_path
from anchorty.server.config import ServerSettings
from anchorty.server.errors import ApiError
from anchorty.utils.jsonx import read_json, write_json
from anchorty.utils.logging import get_logger
from anchorty.utils.text import sha256_bytes

_CODES = {"ok": None, "empty": "no_readable_text", "error": "unreadable", "unsupported": "wrong_type"}
RESERVE = 500 * 1024 * 1024
log = get_logger("server.files")
_lock = threading.Lock()


@contextmanager
def changing(folder: Path) -> Iterator[None]:
    """One change to an agent's files at a time, also between the web process and a worker that looks at web pages."""
    with _lock, (folder / ".lock").open("w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        yield


def clean_name(raw: str) -> str:
    """A plain file name: no folders, no control characters, nothing hidden, a sane length."""
    name = unicodedata.normalize("NFC", re.split(r"[/\\]", raw)[-1])
    name = "".join(ch for ch in name if ch.isprintable() and ch not in '<>:"|?*').strip().lstrip(".")
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    stem = stem.encode()[:120].decode(errors="ignore").strip()
    return f"{stem or 'file'}.{ext[:10]}" if ext else stem or "file"


PAGES = ".pages.json"  # which files came from which web address; kept with the files so versions carry it along


def visible(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.is_file() and not p.name.startswith(".")) if folder.is_dir() else []


def web_pages(folder: Path) -> dict[str, dict]:
    path = folder / PAGES
    return read_json(path) if path.exists() else {}


def save_web_pages(folder: Path, pages: dict[str, dict]) -> None:
    names = {p.name for p in visible(folder)}
    write_json(folder / PAGES, {k: v for k, v in pages.items() if k in names})


def _to_read_later(doc: LoadedDocument) -> bool:
    return bool(doc.unread_pages) and ocr.available()


def _looks(doc: LoadedDocument, data: bytes) -> list[str]:
    """The pages of a PDF that are only pictures, by what one sees on them. Nothing where nobody can read them anyway."""
    if doc.kind != "pdf" or not ocr.available():
        return []
    return [str(len(doc.unread_pages)), *(sha256_bytes(pdf_text.render_page(data, n, 400).tobytes()) for n in doc.unread_pages[:300])]


def says_something_new(name: str, before: bytes, data: bytes) -> bool:
    """Is this version of a web page a change? Both are read alike, so a better reader is none, and neither is a new date inside the file.
    Raises if there is nothing to read on it, or if its text gave way to pictures: nobody knows yet whether those can be read, and a retest
    would not notice, because the tests about a text go when the text goes. The owner decides then."""
    if data == before:
        return False
    old, new = load_bytes(name, before), load_bytes(name, data)
    only_pictures = {p.number for p in new.pages} <= set(new.unread_pages)
    lost = (len(new.unread_pages) > len(old.unread_pages) or new.unread_pages and only_pictures) and new.char_count < old.char_count * (0.5 if ocr.available() else 0.9)
    if lost or not (new.ok or _to_read_later(new)):
        raise ApiError(422, "no_readable_text", "There is nothing to read on this page any more.")
    return new.text != old.text or _looks(new, data) != _looks(old, before)


def scans_waiting(folder: Path) -> bool:
    """Are there scanned pages that another build would read? One build reads a limited number."""
    return ocr.available() and any(set(load_path(p).unread_pages) - ocr.failed(folder, sha256_bytes(p.read_bytes())) for p in visible(folder))


def describe(doc: LoadedDocument, size: int, url: str | None = None) -> dict:
    later = _to_read_later(doc)
    status = "ok" if later else doc.status
    return {"name": doc.filename, "size": size, "status": status, "problem": _CODES[status], "pages": len(doc.pages) or None,
            "rows": len(doc.rows) or None, "characters": doc.char_count, "warnings": doc.warnings[:5], "scanned_pages": len(doc.unread_pages) if later else 0,
            "failed_pages": 0, "url": url}


def need_room(folder: Path, size: int) -> None:
    """Uploads end before the disk is full. The database and running builds need the rest, and without it everything stops."""
    disk = shutil.disk_usage(folder)
    if disk.free - size < min(RESERVE, disk.total // 10):
        log.warning("The data disk is nearly full (%d MB free), so files are refused", disk.free // 1024**2)
        raise ApiError(507, "storage_full", "This site has no room for more files right now.")


def add_file(folder: Path, raw_name: str, data: bytes, cfg: ServerSettings, replaces: str = "", url: str | None = None) -> dict:
    """Keeps a readable file and says what was found in it. An unreadable one is reported and not kept."""
    if len(data) > cfg.max_file_bytes:
        raise ApiError(413, "too_large", "This file is too large.", max_bytes=cfg.max_file_bytes)
    name = clean_name(raw_name)
    doc = load_bytes(name, data)
    if not doc.ok and not _to_read_later(doc):
        return describe(doc, len(data), url) | {"kept": False}
    need_room(folder, len(data))
    with changing(folder):
        existing = visible(folder)
        going = [p for p in existing if p.name == replaces]
        existing = [p for p in existing if p.name != replaces]
        if len(existing) >= cfg.max_files:
            raise ApiError(409, "too_many_files", f"An agent can have up to {cfg.max_files} files.", max_files=cfg.max_files)
        if sum(p.stat().st_size for p in existing) + len(data) > cfg.max_agent_bytes:
            raise ApiError(413, "too_large", "These files are too large together.", max_bytes=cfg.max_agent_bytes)
        taken = {p.name.lower() for p in existing}
        path, n = folder / name, 2
        while path.name.lower() in taken:
            path = folder / f"{Path(name).stem} ({n}){Path(name).suffix}"
            n += 1
        for p in going:
            p.unlink()
        path.write_bytes(data)
        pages = {k: v for k, v in web_pages(folder).items() if k != path.name}
        if url:
            pages[path.name] = {"url": url}
        if pages or (folder / PAGES).exists():
            save_web_pages(folder, pages)
    doc.filename = path.name
    return describe(doc, len(data), url) | {"kept": True}


def list_files(folder: Path) -> list[dict]:
    pages, rows = web_pages(folder), []
    for p in visible(folder):
        doc, facts, tried = load_path(p), pages.get(p.name, {}), set()
        if doc.unread_pages:  # a page that could not be read is not one that will be: it is tried again, but nobody should count on it
            tried = ocr.failed(folder, sha256_bytes(p.read_bytes())) & set(doc.unread_pages)
            doc.unread_pages = [n for n in doc.unread_pages if n not in tried]
        rows.append(describe(doc, p.stat().st_size, facts.get("url")) | {"kept": True, "failed_pages": len(tried), "gone": bool(facts.get("gone")), "unread_since": facts.get("unread_since")})
    return rows


def remove_file(folder: Path, name: str) -> bool:
    with changing(folder):
        match = next((p for p in visible(folder) if p.name == name), None)  # compared, never joined to a path
        if match:
            ocr.forget(folder, match.read_bytes())
            match.unlink()
            if (folder / PAGES).exists():
                save_web_pages(folder, web_pages(folder))
        return match is not None


def note_page(folder: Path, name: str, only_if: str = "", **facts: object) -> bool:
    """Remember something about a web page, such as that it is gone. True if that is news. `only_if` names a fact that has to hold still."""
    with changing(folder):
        pages = web_pages(folder)
        if name not in pages or (only_if and not pages[name].get(only_if)) or all((pages[name].get(k) or None) == (v or None) for k, v in facts.items()):
            return False
        pages[name] |= facts
        save_web_pages(folder, pages)
        return True


def renew_page(folder: Path, name: str, url: str, before: bytes, data: bytes) -> bool:
    """Put the new version of a web page in place of the one it was compared with. False if that one was removed or replaced meanwhile."""
    with changing(folder):
        if web_pages(folder).get(name, {}).get("url") != url or not (folder / name).is_file() or (folder / name).read_bytes() != before:
            return False
        fresh = folder / ".fresh"
        fresh.write_bytes(data)
        os.replace(fresh, folder / name)  # all or nothing, and versions that share the old file on disk keep it
        return True
