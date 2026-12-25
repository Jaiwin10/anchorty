"""Document loaders for PDF, DOCX, PPTX, HTML, TXT/MD, CSV, XLSX and pictures of text.

Every file yields a LoadedDocument, including files that fail: failures carry a status and a readable
error so the UI and reports can show them instead of silently dropping documents.
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Literal

from anchorty.document_processing import ocr
from anchorty.utils.text import sha256_bytes, sha256_text, slugify

SUPPORTED_EXTENSIONS = {".pdf": "pdf", ".docx": "docx", ".txt": "txt", ".md": "md", ".csv": "csv",
                        ".xlsx": "xlsx", ".pptx": "pptx", ".html": "html", ".htm": "html", **ocr.IMAGE_KINDS}
TABULAR_KINDS = {"csv", "xlsx"}
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_UNPACKED_BYTES = 200 * 1024 * 1024  # Office files are zip archives; a tiny one can unpack to gigabytes

DocStatus = Literal["ok", "empty", "error", "unsupported"]


@dataclass
class Page:
    number: int
    text: str


@dataclass
class LoadedDocument:
    doc_id: str
    filename: str
    kind: str
    status: DocStatus
    sha256: str = ""
    pages: list[Page] = field(default_factory=list)
    rows: list[dict] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)
    error: str | None = None
    warnings: list[str] = field(default_factory=list)
    unread_pages: list[int] = field(default_factory=list)  # pages that are only a picture and were not read yet

    @property
    def tabular(self) -> bool:
        """Rows with named columns, whatever the file format."""
        return self.kind in TABULAR_KINDS

    @property
    def text(self) -> str:
        if self.tabular:
            return "\n".join(", ".join(f"{k}: {v}" for k, v in r.items()) for r in self.rows)
        return "\n\n".join(p.text for p in self.pages)

    @property
    def char_count(self) -> int:
        return len(self.text)

    @property
    def ok(self) -> bool:
        return self.status == "ok"

    def summary(self) -> dict:
        return {
            "doc_id": self.doc_id,
            "filename": self.filename,
            "kind": self.kind,
            "status": self.status,
            "chars": self.char_count,
            "pages": len(self.pages),
            "rows": len(self.rows),
            "columns": self.columns,
            "error": self.error,
            "warnings": self.warnings,
        }


def _doc_id(filename: str, digest: str) -> str:
    return f"{slugify(Path(filename).stem, 28)}-{digest[:6]}"


_LOOKALIKES = str.maketrans("OoIlSBZ", "0011582")  # letters that a reader of pictures takes for digits, and the other way round


def _figures(words: list[str]) -> str:
    looks = [w.translate(_LOOKALIKES) for w in words if any(c.isdigit() for c in w) or not w.strip("OoIlSBZ.,:()")]
    return "".join(c for w in looks for c in w if c.isdigit())


def _only_seen(seen: str, typed: str) -> str:
    """What was read from a picture, without what is typed on the page as well, because typed words have no reading mistakes in them.
    Words that only look alike stay if their numbers differ: "27 days" next to "24 days" is something the owner has to know."""
    out = []
    for line in seen.splitlines():
        words = line.split()
        for known in filter(None, (t.split() for t in typed.splitlines())):
            if not {w.lower() for w in known} & {w.lower() for w in words}:
                continue  # comparing every line of a full page with care would take too long
            spots = [(at, at + n) for n in (len(known), len(known) + 1, len(known) - 1) if n for at in range(len(words) - n + 1)]
            alike = {s: SequenceMatcher(None, " ".join(words[slice(*s)]).lower(), " ".join(known).lower(), autojunk=False).ratio() for s in spots}
            best = max(alike, key=alike.get, default=None)  # type: ignore[arg-type]
            if best and alike[best] >= 0.75 and _figures(words[slice(*best)]) == _figures(known):
                del words[slice(*best)]
        out.append(" ".join(words))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def _load_pdf(data: bytes, read: dict[int, str]) -> tuple[list[Page], list[str], list[int]]:
    from anchorty.document_processing.pdf_text import read_pdf, what_is_on

    pages, warnings, unread = [], [], []
    texts = read_pdf(data)
    few_words = [i for i, text in enumerate(texts, start=1) if len(text) < 100]
    kinds = what_is_on(data, few_words) if few_words else {}
    for i, text in enumerate(texts, start=1):
        # Scanner apps write their name under every page, so a few words do not mean that there is nothing left to read
        if i not in read and (kinds[i] != "nothing" if not text else kinds.get(i) == "picture"):
            unread.append(i)
        if seen := _only_seen(read.get(i, ""), text):
            text = f"{text}\n\n{seen}".strip()
            warnings.append(f"page {i} was read from a scan; check important numbers")
        elif not text:
            warnings.append(f"page {i} is empty" if kinds[i] == "nothing" else f"page {i} has no extractable text (scanned image?)")
        elif i in unread:
            warnings.append(f"page {i} is a picture with only a few words of text on it")
        if text:
            pages.append(Page(i, text))
    return pages, warnings, unread


def _load_image(data: bytes, read: dict[int, str]) -> tuple[list[Page], list[str], list[int]]:
    if 1 not in read:
        ocr.open_image(data)  # a broken picture is reported now, not when it is read
        return [], [], [1]
    return ([Page(1, read[1])] if read[1] else []), ["read from a picture; check important numbers"], []


def _load_html(data: bytes) -> tuple[list[Page], list[str]]:
    from anchorty.document_processing.html_text import read_html

    text = read_html(data)
    return ([Page(1, text)] if text else []), []


def _load_docx(data: bytes) -> tuple[list[Page], list[str]]:
    import docx

    document = docx.Document(io.BytesIO(data))
    blocks: list[str] = []
    for para in document.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        style = (para.style.name or "").lower() if para.style is not None else ""
        if style.startswith("heading"):
            text = f"## {text}"
        blocks.append(text)
    for t_index, table in enumerate(document.tables, start=1):
        rows = []
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells]
            rows.append(" | ".join(cells))
        if rows:
            blocks.append(f"Table {t_index}:\n" + "\n".join(rows))
    return ([Page(1, "\n\n".join(blocks))] if blocks else []), []


def _load_text(data: bytes) -> tuple[list[Page], list[str]]:
    warnings = []
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")  # what older Windows programs write; as Latin-1, "10\u201320 days" would lose its dash
        warnings.append("file is not UTF-8; decoded as Windows-1252")
    text = text.replace("\r\n", "\n").strip()
    return ([Page(1, text)] if text else []), warnings


def _load_csv(data: bytes) -> tuple[list[dict], list[str], list[str]]:
    import pandas as pd

    warnings: list[str] = []
    try:
        df = pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False, encoding_errors="replace")
    except pd.errors.EmptyDataError as exc:
        raise ValueError("CSV has no content") from exc
    except pd.errors.ParserError as exc:
        raise ValueError(f"CSV could not be parsed: {exc}") from exc
    if df.shape[1] < 2:
        raise ValueError("CSV has fewer than two columns; expected a header row with named fields")
    unnamed = [c for c in df.columns if str(c).startswith("Unnamed")]
    if unnamed:
        warnings.append(f"{len(unnamed)} unnamed column(s) dropped")
        df = df.drop(columns=unnamed)
    df.columns = [str(c).strip() for c in df.columns]
    df = df[~(df == "").all(axis=1)]
    rows = [{k: str(v).strip() for k, v in rec.items()} for rec in df.to_dict(orient="records")]
    return rows, list(df.columns), warnings


def _check_archive(data: bytes) -> None:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED_BYTES:
            raise ValueError(f"file unpacks to more than {MAX_UNPACKED_BYTES // (1024 * 1024)} MB")


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == datetime.min.time() else value.isoformat(sep=" ", timespec="minutes")
    if isinstance(value, float):
        return f"{value:.10g}" if abs(value) < 1e10 else f"{value:.2f}"
    return " ".join(str(value).split())


def _load_xlsx(data: bytes) -> tuple[list[dict], list[str], list[str]]:
    """Every sheet becomes rows. The header is the first row with two or more filled cells, so title lines are skipped."""
    import openpyxl

    warnings: list[str] = []
    tables: list[tuple[str, list[dict]]] = []
    columns: list[str] = []
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            header: list[str] = []
            rows: list[dict] = []
            for raw in ws.iter_rows(values_only=True):
                cells = [_cell(v) for v in raw]
                if not header:
                    if sum(bool(c) for c in cells) >= 2:
                        header = cells
                    continue
                row = {h: c for h, c in zip(header, cells, strict=False) if h}
                if any(row.values()):
                    rows.append(row)
            if rows:
                tables.append((ws.title, rows))
                columns += [h for h in header if h and h not in columns]
            else:
                warnings.append(f"sheet '{ws.title}' has no table (a header row and at least one data row) and was skipped")
    finally:
        wb.close()
    if len(tables) > 1:
        columns = ["Sheet", *[c for c in columns if c != "Sheet"]]
        tables = [(name, [{**r, "Sheet": name} for r in rows]) for name, rows in tables]
    return [{c: r.get(c, "") for c in columns} for _, rows in tables for r in rows], columns, warnings


def _load_pptx(data: bytes) -> tuple[list[Page], list[str]]:
    from pptx import Presentation

    pages, warnings = [], []
    for i, slide in enumerate(Presentation(io.BytesIO(data)).slides, start=1):
        title = slide.shapes.title
        blocks: list[str] = []

        def collect(shapes, title=title, blocks=blocks) -> None:  # noqa: ANN001
            for shape in shapes:
                if hasattr(shape, "shapes"):  # grouped shapes
                    collect(shape.shapes)
                elif getattr(shape, "has_table", False):
                    blocks.append("\n".join(" | ".join(c.text.strip() for c in row.cells) for row in shape.table.rows))
                elif shape.has_text_frame and shape.text_frame.text.strip():
                    text = shape.text_frame.text.strip()
                    blocks.append(f"## {text}" if title is not None and shape.shape_id == title.shape_id else text)

        collect(slide.shapes)
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None and slide.notes_slide.notes_text_frame.text.strip():
            blocks.append("Speaker notes: " + slide.notes_slide.notes_text_frame.text.strip())
        if blocks:
            pages.append(Page(i, "\n\n".join(blocks)))
        else:
            warnings.append(f"slide {i} has no text (image only?)")
    return pages, warnings


def load_bytes(filename: str, data: bytes, folder: Path | None = None) -> LoadedDocument:
    """`folder` is where the file lives, and with it the text of scans that were read already."""
    ext = Path(filename).suffix.lower()
    kind = SUPPORTED_EXTENSIONS.get(ext)
    digest = sha256_bytes(data)
    doc = LoadedDocument(doc_id=_doc_id(filename, digest), filename=Path(filename).name, kind=kind or ext.lstrip("."), status="ok", sha256=digest)
    if kind is None:
        doc.status = "unsupported"
        doc.error = f"Unsupported file type '{ext or 'none'}'. Supported: {', '.join(SUPPORTED_EXTENSIONS)}"
        return doc
    if len(data) == 0:
        doc.status, doc.error = "empty", "File is empty (0 bytes)"
        return doc
    if len(data) > MAX_FILE_BYTES:
        doc.status, doc.error = "error", f"File exceeds {MAX_FILE_BYTES // (1024 * 1024)} MB limit"
        return doc
    read = ocr.cached(folder, digest) if folder and kind in ("pdf", "image") else {}
    try:
        if kind in ("docx", "xlsx", "pptx"):
            _check_archive(data)
        if kind == "pdf":
            doc.pages, doc.warnings, doc.unread_pages = _load_pdf(data, read)
        elif kind == "image":
            doc.pages, doc.warnings, doc.unread_pages = _load_image(data, read)
        elif kind == "html":
            doc.pages, doc.warnings = _load_html(data)
        elif kind == "docx":
            doc.pages, doc.warnings = _load_docx(data)
        elif kind in ("txt", "md"):
            doc.pages, doc.warnings = _load_text(data)
        elif kind == "csv":
            doc.rows, doc.columns, doc.warnings = _load_csv(data)
        elif kind == "xlsx":
            doc.rows, doc.columns, doc.warnings = _load_xlsx(data)
        elif kind == "pptx":
            doc.pages, doc.warnings = _load_pptx(data)
    except Exception as exc:  # parsers raise many exception types for corrupt files; all are reported, none swallowed
        doc.status = "error"
        doc.error = f"Could not read {kind.upper()} file: {type(exc).__name__}: {exc}"
        return doc
    if (doc.tabular and not doc.rows) or (not doc.tabular and doc.char_count < 20):
        doc.status = "empty"
        doc.error = f"{kind.upper()} has no data rows under a header" if doc.tabular else "No extractable text found in document"
    if read:  # what was read from its pictures belongs to a file: whatever was made from it before that has to be made again
        doc.sha256 = sha256_text(digest + doc.text)
    return doc


def load_path(path: str | Path) -> LoadedDocument:
    path = Path(path)
    try:
        data = path.read_bytes()
    except OSError as exc:
        return LoadedDocument(doc_id=slugify(path.stem), filename=path.name, kind=path.suffix.lstrip("."), status="error", error=str(exc))
    return load_bytes(path.name, data, path.parent)


def load_folder(folder: str | Path) -> list[LoadedDocument]:
    folder = Path(folder)
    if not folder.is_dir():
        raise FileNotFoundError(f"Document folder not found: {folder}")
    files = sorted(p for p in folder.iterdir() if p.is_file() and not p.name.startswith("."))
    return [load_path(p) for p in files]
