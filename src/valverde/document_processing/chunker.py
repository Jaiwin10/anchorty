"""Chunking: paragraph-aware packing for prose, row groups for CSV. Chunk ids are stable across runs."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from valverde.document_processing.loaders import LoadedDocument
from valverde.schemas.agent import ChunkingConfig

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    source: str
    kind: str
    text: str
    page: int | None = None
    section: str | None = None
    row_start: int | None = None
    row_end: int | None = None

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> Chunk:
        return cls(**d)

    def header(self) -> str:
        loc = f"p.{self.page}" if self.page else (f"rows {self.row_start}-{self.row_end}" if self.row_start is not None else "")
        return f"[{self.chunk_id}] {self.source}{(' ' + loc) if loc else ''}"


def _split_long(paragraph: str, size: int) -> list[str]:
    if len(paragraph) <= size:
        return [paragraph]
    sentences = _SENTENCE_SPLIT.split(paragraph)
    out, cur = [], ""
    for s in sentences:
        if len(s) > size:  # pathological sentence: hard wrap
            if cur:
                out.append(cur)
                cur = ""
            out.extend(s[i : i + size] for i in range(0, len(s), size))
            continue
        if len(cur) + len(s) + 1 > size and cur:
            out.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        out.append(cur)
    return out


def _overlap_tail(text: str, overlap: int) -> str:
    if overlap <= 0 or len(text) <= overlap:
        return "" if overlap <= 0 else text
    tail = text[-overlap:]
    # start the overlap at a sentence or word boundary
    m = re.search(r"(?<=[.!?])\s+", tail)
    if m and m.end() < len(tail) - 20:
        return tail[m.end() :]
    sp = tail.find(" ")
    return tail[sp + 1 :] if sp != -1 else tail


def _heading_of(paragraph: str) -> str | None:
    line = paragraph.strip().splitlines()[0] if paragraph.strip() else ""
    if line.startswith("#"):
        return line.lstrip("# ").strip()[:80]
    if 3 <= len(line) <= 70 and (line.isupper() or re.match(r"^(\d+(\.\d+)*\.?|Section \d+|Article \d+)\s+\S", line)):
        return line[:80]
    return None


def chunk_text_document(doc: LoadedDocument, cfg: ChunkingConfig) -> list[Chunk]:
    chunks: list[Chunk] = []
    idx = 0
    section: str | None = None
    for page in doc.pages:
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", page.text) if p.strip()]
        if len(paragraphs) == 1 and len(paragraphs[0]) > cfg.chunk_size:
            # PDFs often lack blank lines; fall back to single newlines as paragraph breaks
            paragraphs = [p.strip() for p in page.text.split("\n") if p.strip()]
        current = ""
        for para in paragraphs:
            heading = _heading_of(para)
            if heading:
                section = heading
            for piece in _split_long(para, cfg.chunk_size):
                if current and len(current) + len(piece) + 2 > cfg.chunk_size:
                    chunks.append(Chunk(f"{doc.doc_id}#c{idx}", doc.doc_id, doc.filename, doc.kind, current, page.number, section))
                    idx += 1
                    current = _overlap_tail(current, cfg.chunk_overlap)
                current = f"{current}\n{piece}".strip() if current else piece
        if current.strip():
            chunks.append(Chunk(f"{doc.doc_id}#c{idx}", doc.doc_id, doc.filename, doc.kind, current, page.number, section))
            idx += 1
    return chunks


def chunk_csv_document(doc: LoadedDocument, cfg: ChunkingConfig) -> list[Chunk]:
    chunks: list[Chunk] = []
    n = cfg.csv_rows_per_chunk
    for start in range(0, len(doc.rows), n):
        group = doc.rows[start : start + n]
        lines = []
        for offset, row in enumerate(group):
            fields = "; ".join(f"{k}: {v}" for k, v in row.items() if v != "")
            lines.append(f"Row {start + offset + 1} of {doc.filename} - {fields}")
        chunks.append(
            Chunk(
                f"{doc.doc_id}#r{start + 1}",
                doc.doc_id,
                doc.filename,
                "csv",
                "\n".join(lines),
                row_start=start + 1,
                row_end=start + len(group),
            )
        )
    return chunks


def chunk_documents(docs: list[LoadedDocument], cfg: ChunkingConfig) -> list[Chunk]:
    out: list[Chunk] = []
    for d in docs:
        if not d.ok:
            continue
        out.extend(chunk_csv_document(d, cfg) if d.kind == "csv" else chunk_text_document(d, cfg))
    return out
