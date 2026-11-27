"""Document loaders for PDF, DOCX, TXT/MD and CSV.

Every file yields a LoadedDocument, including files that fail: failures carry a status and a readable
error so the UI and reports can show them instead of silently dropping documents.
"""

from __future__ import annotations

import io
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from anchorty.utils.text import sha256_bytes, slugify

SUPPORTED_EXTENSIONS = {".pdf": "pdf", ".docx": "docx", ".txt": "txt", ".md": "md", ".csv": "csv"}
MAX_FILE_BYTES = 25 * 1024 * 1024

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

    @property
    def text(self) -> str:
        if self.kind == "csv":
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


def _load_pdf(data: bytes) -> tuple[list[Page], list[str]]:
    import pymupdf

    pages, warnings = [], []
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        if pdf.needs_pass:
            raise ValueError("PDF is password-protected")
        for i, page in enumerate(pdf, start=1):
            # text blocks = visual paragraphs; joining a block's lines undoes PDF hard-wrapping. NFKC folds ligatures (ﬀ -> ff).
            blocks = [b for b in page.get_text("blocks", sort=True) if b[6] == 0]
            paras = [" ".join(unicodedata.normalize("NFKC", b[4]).split()) for b in blocks]
            text = "\n\n".join(p for p in paras if p).strip()
            if text:
                pages.append(Page(i, text))
            else:
                warnings.append(f"page {i} has no extractable text (scanned image?)")
    return pages, warnings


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
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
        warnings.append("file is not UTF-8; decoded as Latin-1")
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


def load_bytes(filename: str, data: bytes) -> LoadedDocument:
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
    try:
        if kind == "pdf":
            doc.pages, doc.warnings = _load_pdf(data)
        elif kind == "docx":
            doc.pages, doc.warnings = _load_docx(data)
        elif kind in ("txt", "md"):
            doc.pages, doc.warnings = _load_text(data)
        elif kind == "csv":
            doc.rows, doc.columns, doc.warnings = _load_csv(data)
    except Exception as exc:  # parsers raise many exception types for corrupt files; all are reported, none swallowed
        doc.status = "error"
        doc.error = f"Could not read {kind.upper()} file: {type(exc).__name__}: {exc}"
        return doc
    if (kind == "csv" and not doc.rows) or (kind != "csv" and doc.char_count < 20):
        doc.status = "empty"
        doc.error = "CSV has a header but no data rows" if kind == "csv" else "No extractable text found in document"
    return doc


def load_path(path: str | Path) -> LoadedDocument:
    path = Path(path)
    try:
        data = path.read_bytes()
    except OSError as exc:
        return LoadedDocument(doc_id=slugify(path.stem), filename=path.name, kind=path.suffix.lstrip("."), status="error", error=str(exc))
    return load_bytes(path.name, data)


def load_folder(folder: str | Path) -> list[LoadedDocument]:
    folder = Path(folder)
    if not folder.is_dir():
        raise FileNotFoundError(f"Document folder not found: {folder}")
    files = sorted(p for p in folder.iterdir() if p.is_file() and not p.name.startswith("."))
    return [load_path(p) for p in files]
