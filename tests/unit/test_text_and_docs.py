from __future__ import annotations

import io

import pymupdf
import pytest

from anchorty.document_processing import chunk_documents, load_bytes
from anchorty.document_processing.profile import render_profiles
from anchorty.schemas.agent import ChunkingConfig
from anchorty.utils.jsonx import JsonExtractionError, extract_json
from anchorty.utils.text import fact_support, numbers, quote_in_text


def test_numbers_canonical():
    assert numbers("Pay is $1,200.50 and 24 days; also 3.0") == {"1200.5", "24", "3"}


def test_fact_support_requires_exact_numbers():
    text = "All shore staff receive 24 days of paid annual leave per calendar year."
    assert fact_support("24 days of annual leave", text) == 1.0
    assert fact_support("25 days of annual leave", text) == 0.0
    assert 0 < fact_support("annual leave for crew members", text) < 1


def test_quote_in_text_verbatim_and_near():
    text = "Employees may carry forward up to 5 unused days into the next year."
    assert quote_in_text("carry forward up to 5 unused days", text)
    assert quote_in_text("Employees may carry forward up to 5 unused days in to the next year", text)
    assert not quote_in_text("carry forward up to 10 unused days", text)


def test_extract_json_variants():
    assert extract_json('{"a": 1}') == {"a": 1}
    assert extract_json("<think>hmm</think>\n```json\n{\"a\": 2}\n```") == {"a": 2}
    assert extract_json("Sure! here: {\"a\": 3} hope it helps") == {"a": 3}
    with pytest.raises(JsonExtractionError):
        extract_json("no json here")


def _pdf_bytes(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_textbox(pymupdf.Rect(50, 50, 550, 800), text, fontsize=11)
    out = doc.tobytes()
    doc.close()
    return out


def test_pdf_docx_txt_csv_loaders():
    pdf = load_bytes("policy.pdf", _pdf_bytes("Sick leave is 10 days per year for all shore staff members."))
    assert pdf.ok and "10 days" in pdf.text and pdf.pages[0].number == 1

    import docx

    d = docx.Document()
    d.add_heading("Benefits", level=1)
    d.add_paragraph("Dental cover reimburses 80 percent of routine treatment.")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Plan", "Limit"
    t.cell(1, 0).text, t.cell(1, 1).text = "Basic", "500"
    buf = io.BytesIO()
    d.save(buf)
    dx = load_bytes("benefits.docx", buf.getvalue())
    assert dx.ok and "## Benefits" in dx.text and "Basic | 500" in dx.text

    csv = load_bytes("parts.csv", b"part_number,name,price\nPN-1,Pump,10\n,,\nPN-2,Valve,20\n")
    assert csv.ok and len(csv.rows) == 2 and csv.columns == ["part_number", "name", "price"]
    assert load_bytes("notes.txt", "Caf\xe9 policy text that is long enough".encode("latin-1")).warnings


@pytest.mark.parametrize(
    ("name", "data", "status"),
    [
        ("broken.pdf", b"%PDF-1.4 garbage", "error"),
        ("empty.txt", b"", "empty"),
        ("blank.txt", b"   \n  ", "empty"),
        ("sheet.xlsx", b"PK..", "error"),
        ("deck.key", b"PK..", "unsupported"),
        ("one_col.csv", b"only\n1\n2\n", "error"),
        ("bad.docx", b"not a zip", "error"),
    ],
)
def test_bad_documents_are_reported_not_dropped(name, data, status):
    d = load_bytes(name, data)
    assert d.status == status and d.error


def test_chunker_overlap_and_csv_rows():
    text = "\n\n".join(f"Paragraph {i}. " + f"This sentence adds detail about policy number {i}. " * 6 for i in range(6))
    doc = load_bytes("long.txt", text.encode())
    chunks = chunk_documents([doc], ChunkingConfig(chunk_size=400, chunk_overlap=80))
    assert len(chunks) > 3 and all(len(c.text) <= 520 for c in chunks)
    assert len({c.chunk_id for c in chunks}) == len(chunks)
    csv = load_bytes("parts.csv", b"part_number,name\nPN-1,Pump\nPN-2,Valve\nPN-3,Seal\n")
    rows = chunk_documents([csv], ChunkingConfig(csv_rows_per_chunk=2))
    assert [c.row_start for c in rows] == [1, 3] and "PN-2" in rows[0].text
    again = chunk_documents([doc], ChunkingConfig(chunk_size=400, chunk_overlap=80))
    assert [c.chunk_id for c in again] == [c.chunk_id for c in chunks]


def test_profiles_show_errors():
    out = render_profiles([load_bytes("x.pdf", b"bad"), load_bytes("p.csv", b"a,b\n1,2\n")])
    assert "ERROR" in out and "Columns: a, b" in out
