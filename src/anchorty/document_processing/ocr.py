"""Reads scans and photos with a small model that runs on this machine (RapidOCR, Apache 2.0). Nothing is sent anywhere.

A page takes seconds, so it is read once, in the background, and the text is kept in `.ocr/` next to the file. Loading a
file only ever looks there. Without the optional package, scans are reported as unreadable, as before.
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import statistics
import threading
from collections.abc import Callable
from pathlib import Path

from anchorty.document_processing import pdf_text
from anchorty.utils.logging import get_logger
from anchorty.utils.text import sha256_bytes

log = get_logger("ocr")
IMAGE_KINDS = {".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image"}
MAX_PAGES = 60  # for one agent; more is reported, not silently dropped
MAX_PIXELS = 50_000_000
LONG_SIDE = 2600
_ONE_AT_A_TIME = threading.Lock()  # each page needs most of a gigabyte for a moment


def available() -> bool:
    return importlib.util.find_spec("rapidocr") is not None


def _cache(folder: Path, sha: str) -> Path:
    return folder / ".ocr" / f"{sha}.json"


def cached(folder: Path, sha: str) -> dict[int, str]:
    """Page number to text, for the pages of this file that were read already."""
    return {n: text for n, text in _saved(folder, sha).items() if n > 0}


def failed(folder: Path, sha: str) -> set[int]:
    """Pages that could not be read when it was tried. Every build tries again, but nobody should start one only for them."""
    return {-n for n in _saved(folder, sha) if n < 0}


def _saved(folder: Path, sha: str) -> dict[int, str]:
    """The same with the failures: page 7 is noted as -7 if it could not be read."""
    try:
        return {int(k): v for k, v in json.loads(_cache(folder, sha).read_text(encoding="utf-8")).items()}
    except (OSError, ValueError):
        return {}


def open_image(data: bytes):  # noqa: ANN201
    from PIL import Image, ImageOps

    img = Image.open(io.BytesIO(data))
    if img.width * img.height > MAX_PIXELS:
        raise ValueError(f"image has more than {MAX_PIXELS // 1_000_000} million pixels")
    img = ImageOps.exif_transpose(img).convert("RGB")  # phones store photos lying on their side
    img.thumbnail((LONG_SIDE, LONG_SIDE))
    return img


class _Reader:
    def __init__(self) -> None:
        import logging

        from rapidocr import RapidOCR

        logging.getLogger("RapidOCR").setLevel(logging.ERROR)
        self._ocr = RapidOCR(params={"Global.log_level": "error", "Global.text_score": 0.4})

    def text(self, img) -> str:  # noqa: ANN001
        import numpy as np

        got = self._ocr(np.asarray(img)[:, :, ::-1].copy())
        if got.boxes is None or not len(got.boxes):
            return ""
        boxes = [(box, str(t).strip()) for box, t in zip(got.boxes, got.txts, strict=True) if str(t).strip()]
        if not boxes:
            return ""
        size = statistics.median(float(b[3][1] - b[0][1]) for b, _ in boxes)
        lines = []
        for b, t in boxes:
            xs, ys = [float(p[0]) for p in b], [float(p[1]) for p in b]
            lines.append(pdf_text._Line(t, min(xs), max(xs), -sum(ys) / 4, max(1.0, 0.8 * size), ("", ""), False))
        return "\n\n".join(pdf_text._clean(p) for p in pdf_text._paragraphs(_reading_order(lines)) if p.strip())


def _reading_order(lines: list) -> list:
    """Top to bottom, and left to right within a row. Boxes of a tilted page are not exactly level."""
    rows: list[list] = []
    for line in sorted(lines, key=lambda x: -x.base):
        if rows and abs(rows[-1][0].base - line.base) < 0.5 * line.size:
            rows[-1].append(line)
        else:
            rows.append([line])
    return [x for row in rows for x in sorted(row, key=lambda x: x.left)]


def read_scans(folder: Path, on_page: Callable[[str, int, int], None] | None = None, max_pages: int = MAX_PAGES) -> dict[str, int]:
    """Read every page in `folder` that is only a picture. Pages without any text come first, since the others may not be scans at all, and
    pages that could not be read before come last. Returns how many pages were left unread per file."""
    if not available() or not folder.is_dir():
        return {}
    from anchorty.document_processing.loaders import load_path

    todo: list[tuple[int, Path, list[int]]] = []
    for p in sorted(folder.iterdir()):
        if p.is_file() and not p.name.startswith(".") and (doc := load_path(p)).unread_pages:
            some_text, tried = {page.number for page in doc.pages}, failed(folder, sha256_bytes(p.read_bytes()))
            for turn in range(3):
                if pages := [n for n in doc.unread_pages if (2 if n in tried else int(n in some_text)) == turn]:
                    todo.append((turn, p, pages))
    if not todo:
        return {}
    left: dict[str, int] = {}
    total, done = min(max_pages, sum(len(pages) for *_, pages in todo)), 0
    with _ONE_AT_A_TIME:
        reader = _Reader()
        for _, path, pages in sorted(todo, key=lambda x: x[0]):
            data = path.read_bytes()
            sha = sha256_bytes(data)
            found = _saved(folder, sha)
            for n in pages:
                if done >= max_pages:
                    left[path.name] = left.get(path.name, 0) + 1
                    continue
                try:
                    img = open_image(data) if path.suffix.lower() in IMAGE_KINDS else pdf_text.render_page(data, n, LONG_SIDE)
                    found[n] = reader.text(img)
                    found.pop(-n, None)
                except Exception:  # one strange page must not cost the others; it stays unread, so the next build tries again
                    log.exception("Page %d of %s could not be read", n, path.name)
                    found[-n] = ""
                    left[path.name] = left.get(path.name, 0) + 1
                done += 1
                _save(_cache(folder, sha), found)  # page by page: a restart does not begin again
                if on_page:
                    on_page(path.name, done, total)
    return left


def _save(path: Path, pages: dict[int, str]) -> None:
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def forget(folder: Path, data: bytes) -> None:
    _cache(folder, sha256_bytes(data)).unlink(missing_ok=True)
