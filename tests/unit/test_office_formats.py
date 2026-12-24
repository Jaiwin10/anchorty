"""Spreadsheets and slide decks are knowledge too, and an uploaded archive must not be able to exhaust the server."""

from __future__ import annotations

import datetime as dt
import io
import zipfile

import openpyxl
from pptx import Presentation
from pptx.util import Inches

from anchorty.document_processing import loaders
from anchorty.document_processing.chunker import chunk_documents
from anchorty.document_processing.loaders import load_bytes
from anchorty.document_processing.profile import render_profiles
from anchorty.schemas.agent import ChunkingConfig
from anchorty.tools.base import ToolContext
from anchorty.tools.registry import get_tool


def _xlsx(sheets: dict[str, list[list]]) -> bytes:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_workbook_rows_keep_their_sheet_and_plain_values():
    doc = load_bytes("prices.xlsx", _xlsx({
        "Pumps": [["Price list 2026"], ["Part", "Price", "Valid from"], ["P-100", 12.0, dt.datetime(2026, 3, 1)], [None, None, None], ["P-200", 7.5, None]],
        "Valves": [["Part", "Lead time"], ["V-9", 14]],
        "Notes": [["Internal only"]],
    }))
    assert doc.ok and doc.tabular and doc.kind == "xlsx"
    assert doc.rows[0] == {"Sheet": "Pumps", "Part": "P-100", "Price": "12", "Valid from": "2026-03-01", "Lead time": ""}
    assert doc.rows[1]["Price"] == "7.5"
    assert doc.rows[2] == {"Sheet": "Valves", "Part": "V-9", "Price": "", "Valid from": "", "Lead time": "14"}
    assert any("Notes" in w for w in doc.warnings)


def test_single_sheet_workbook_has_no_sheet_column_and_works_as_a_lookup_table():
    doc = load_bytes("parts.xlsx", _xlsx({"Sheet1": [["Part", "Price"], ["P-100", 12], ["P-200", 9]]}))
    assert doc.columns == ["Part", "Price"]
    out = get_tool("csv_lookup").execute({"filters": {"Part": "P-200"}}, ToolContext(csv_documents={doc.filename: doc}))
    assert out["rows"][0]["Price"] == "9"
    chunks = chunk_documents([doc], ChunkingConfig())
    assert len(chunks) == 2 and chunks[1].text == "Row 2 of parts.xlsx - Part: P-200; Price: 9"
    assert "Columns: Part, Price" in render_profiles([doc])


def test_slides_become_pages_with_tables_and_notes():
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "Travel policy"
    s.placeholders[1].text = "Book flights 14 days ahead."
    s.notes_slide.notes_text_frame.text = "Applies to contractors as well."
    t = prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_table(2, 2, Inches(1), Inches(1), Inches(4), Inches(1)).table
    for (r, c), v in {(0, 0): "City", (0, 1): "Limit", (1, 0): "Oslo", (1, 1): "210 USD"}.items():
        t.cell(r, c).text = v
    buf = io.BytesIO()
    prs.save(buf)
    doc = load_bytes("travel.pptx", buf.getvalue())
    assert doc.ok and [p.number for p in doc.pages] == [1, 2]
    assert "## Travel policy" in doc.pages[0].text and "14 days" in doc.pages[0].text and "contractors" in doc.pages[0].text
    assert "Oslo | 210 USD" in doc.pages[1].text


def test_archive_that_unpacks_too_large_is_refused(monkeypatch):
    monkeypatch.setattr(loaders, "MAX_UNPACKED_BYTES", 1000)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", "0" * 50_000)
    for name in ("bomb.xlsx", "bomb.docx", "bomb.pptx"):
        doc = load_bytes(name, buf.getvalue())
        assert doc.status == "error" and "unpacks to more than" in doc.error


def test_corrupt_workbook_is_reported_not_raised():
    assert load_bytes("bad.xlsx", b"not a zip at all").status == "error"
