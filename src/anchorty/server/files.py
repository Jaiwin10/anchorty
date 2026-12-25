"""The files of an agent that is still being set up. Each is read on arrival, so a bad one is known at once."""

from __future__ import annotations

import fcntl
import os
import re
import shutil
import threading
import time
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from anchorty.document_processing import ocr
from anchorty.document_processing.loaders import LoadedDocument, load_bytes, load_path
from anchorty.server.config import ServerSettings
from anchorty.server.errors import ApiError
from anchorty.utils.jsonx import read_json, write_json
from anchorty.utils.logging import get_logger
from anchorty.utils.text import sha256_text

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


def text_hash(name: str, data: bytes) -> str:
    """Of what can be read, so a page that only changes its advertising counts as unchanged."""
    return sha256_text(load_bytes(name, data).text)


def _to_read_later(doc: LoadedDocument) -> bool:
    return bool(doc.unread_pages) and ocr.available()


def describe(doc: LoadedDocument, size: int, url: str | None = None) -> dict:
    later = _to_read_later(doc)
    status = "ok" if later else doc.status
    return {"name": doc.filename, "size": size, "status": status, "problem": _CODES[status], "pages": len(doc.pages) or None,
            "rows": len(doc.rows) or None, "characters": doc.char_count, "warnings": doc.warnings[:5], "scanned_pages": len(doc.unread_pages) if later else 0, "url": url}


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
            pages[path.name] = {"url": url, "text": sha256_text(doc.text), "checked_at": time.time()}
        if pages or (folder / PAGES).exists():
            save_web_pages(folder, pages)
    doc.filename = path.name
    return describe(doc, len(data), url) | {"kept": True}


def list_files(folder: Path) -> list[dict]:
    pages = web_pages(folder)
    return [describe(load_path(p), p.stat().st_size, pages.get(p.name, {}).get("url")) | {"kept": True, "gone": bool(pages.get(p.name, {}).get("gone")),
            "unread_since": pages.get(p.name, {}).get("unread_since")} for p in visible(folder)]


def remove_file(folder: Path, name: str) -> bool:
    with changing(folder):
        match = next((p for p in visible(folder) if p.name == name), None)  # compared, never joined to a path
        if match:
            ocr.forget(folder, match.read_bytes())
            match.unlink()
            if (folder / PAGES).exists():
                save_web_pages(folder, web_pages(folder))
        return match is not None


def note_page(folder: Path, name: str, **facts: object) -> bool:
    """Remember something about a web page, such as that it is gone. True if that is news."""
    with changing(folder):
        pages = web_pages(folder)
        if name not in pages or all((pages[name].get(k) or None) == (v or None) for k, v in facts.items()):
            return False
        pages[name] |= facts
        save_web_pages(folder, pages)
        return True


def renew_page(folder: Path, name: str, url: str, data: bytes, digest: str) -> bool:
    """Put the new text of a web page in place of the old. False if the owner removed or changed that file meanwhile."""
    with changing(folder):
        pages = web_pages(folder)
        if pages.get(name, {}).get("url") != url or not (folder / name).is_file():
            return False
        fresh = folder / ".fresh"
        fresh.write_bytes(data)
        os.replace(fresh, folder / name)  # all or nothing, and versions that share the old file on disk keep it
        pages[name] |= {"text": digest, "checked_at": time.time()}
        save_web_pages(folder, pages)
        return True
