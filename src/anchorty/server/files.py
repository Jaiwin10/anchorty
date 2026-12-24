"""The files of an agent that is still being set up. Each is read on arrival, so a bad one is known at once."""

from __future__ import annotations

import re
import threading
import unicodedata
from pathlib import Path

from anchorty.document_processing.loaders import LoadedDocument, load_bytes, load_path
from anchorty.server.config import ServerSettings
from anchorty.server.errors import ApiError

_CODES = {"ok": None, "empty": "no_readable_text", "error": "unreadable", "unsupported": "wrong_type"}
_lock = threading.Lock()


def clean_name(raw: str) -> str:
    """A plain file name: no folders, no control characters, nothing hidden, a sane length."""
    name = unicodedata.normalize("NFC", re.split(r"[/\\]", raw)[-1])
    name = "".join(ch for ch in name if ch.isprintable() and ch not in '<>:"|?*').strip().lstrip(".")
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    stem = stem.encode()[:120].decode(errors="ignore").strip()
    return f"{stem or 'file'}.{ext[:10]}" if ext else stem or "file"


def describe(doc: LoadedDocument, size: int) -> dict:
    return {"name": doc.filename, "size": size, "status": doc.status, "problem": _CODES[doc.status], "pages": len(doc.pages) or None,
            "rows": len(doc.rows) or None, "characters": doc.char_count, "warnings": doc.warnings[:5]}


def add_file(folder: Path, raw_name: str, data: bytes, cfg: ServerSettings, replaces: str = "") -> dict:
    """Keeps a readable file and says what was found in it. An unreadable one is reported and not kept."""
    if len(data) > cfg.max_file_bytes:
        raise ApiError(413, "too_large", "This file is too large.", max_bytes=cfg.max_file_bytes)
    name = clean_name(raw_name)
    doc = load_bytes(name, data)
    if not doc.ok:
        return describe(doc, len(data)) | {"kept": False}
    with _lock:
        existing = [p for p in folder.iterdir() if p.is_file()]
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
    doc.filename = path.name
    return describe(doc, len(data)) | {"kept": True}


def list_files(folder: Path) -> list[dict]:
    return [describe(load_path(p), p.stat().st_size) | {"kept": True} for p in sorted(folder.iterdir()) if p.is_file()] if folder.is_dir() else []


def remove_file(folder: Path, name: str) -> bool:
    match = next((p for p in folder.iterdir() if p.is_file() and p.name == name), None)  # compared, never joined to a path
    if match:
        match.unlink()
    return match is not None
