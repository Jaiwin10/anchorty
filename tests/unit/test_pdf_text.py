"""Paragraphs, tables, columns and broken words come out of a PDF the way a person reads them."""

from __future__ import annotations

import io
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from reportlab.lib import colors, pdfencrypt
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import BaseDocTemplate, Frame, PageBreak, PageTemplate, Paragraph, Table

from anchorty.document_processing.loaders import load_bytes, load_folder
from anchorty.document_processing.pdf_text import _BROKEN_WORD, _mend, read_pdf
from anchorty.utils.jsonx import read_json
from anchorty.utils.text import quote_in_text

BODY = ParagraphStyle("b", fontName="Helvetica", fontSize=10, leading=13, spaceAfter=7)
HEAD = ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=10.5, leading=14)
DEMOS = Path(__file__).resolve().parents[2] / "demos"


def _pdf(*flow, columns: int = 1) -> bytes:  # noqa: ANN002
    buf = io.BytesIO()
    width = 480 / columns
    doc = BaseDocTemplate(buf, pagesize=(595, 842))
    doc.addPageTemplates(PageTemplate(frames=[Frame(56 + i * width, 60, width - 14, 700) for i in range(columns)]))
    doc.build(list(flow))
    return buf.getvalue()


def _paras(data: bytes) -> list[str]:
    return "\n\n".join(read_pdf(data)).split("\n\n")


def test_wrapped_lines_join_and_headings_stay_apart():
    one = "Shore staff may carry over up to five unused days into the next calendar year, and those days must be used by the end of March at the latest."
    two = "Requests go to the head of department. " * 5
    assert _paras(_pdf(Paragraph("Carry over", HEAD), Paragraph(one, BODY), Paragraph(two, BODY))) == ["Carry over", one, two.strip()]


def test_table_rows_stay_whole_and_separate():
    cell = [Paragraph("Up to 60 dollars every month after the probation period has ended", BODY)]
    rows = [["Benefit", "Amount", "Who"], ["Meal allowance", "12 dollars", "Everyone"], ["Gym subsidy", cell, "Everyone"]]
    out = _paras(_pdf(Table(rows, colWidths=[120, 170, 100], style=[("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")])))
    assert out[:2] == ["Benefit Amount Who", "Meal allowance 12 dollars Everyone"]
    assert "Up to 60 dollars every month after the probation period has ended" in " ".join(out[2:])


def test_columns_are_read_one_after_the_other():
    left, right = "The left column talks about leave and nothing else. " * 40, "The right column talks about travel and nothing else. " * 20
    out = _paras(_pdf(Paragraph(left, BODY), Paragraph(right, BODY), columns=2))
    text = " ".join(out)
    assert text.count("The left column talks about leave and nothing else.") == 40 and text.count("The right column talks about travel and nothing else.") == 20


def test_numbered_paragraph_with_a_wide_indent_is_not_a_table():
    buf = io.BytesIO()
    c = Canvas(buf)
    for i, (label, text) in enumerate([("2.", "This rule applies to everybody who works in the office for more"), ("", "than two days a week, whether or not they are employed by us.")]):
        c.drawString(56, 700 - 13 * i, label)
        c.drawString(90, 700 - 13 * i, text)
    c.save()
    assert _paras(buf.getvalue()) == ["2. This rule applies to everybody who works in the office for more than two days a week, whether or not they are employed by us."]


@pytest.mark.parametrize(("broken", "expected"), [
    ("a compre-hensive plan", "a comprehensive plan"),
    ("the carried-forward days; carried-forward leave", "the carried-forward days; carried-forward leave"),
    ("write to hr@meridian-fleet.example", "write to hr@meridian-fleet.example"),
    ("policy HR-004 and PN-77", "policy HR-004 and PN-77"),
    ("the decision-making body: a decision, making sense", "the decision-making body: a decision, making sense"),
    ("Anglo-American law", "Anglo-American law"),
])
def test_words_broken_at_a_line_end(broken, expected):
    first, rest = broken.split("-", 1)
    assert _mend([f"{first}{_BROKEN_WORD} {rest}"]) == [expected]


def test_page_numbers_empty_pages_and_passwords():
    doc = load_bytes("a.pdf", _pdf(Paragraph("The first page has enough text to be read.", BODY), PageBreak(), PageBreak(), Paragraph("The last page also has some.", BODY)))
    assert doc.ok and [p.number for p in doc.pages][0] == 1
    buf = io.BytesIO()
    c = Canvas(buf)
    c.showPage()
    c.save()
    blank = load_bytes("scan.pdf", buf.getvalue())
    assert blank.status == "empty" and "page 1 has no extractable text" in blank.warnings[0]
    buf = io.BytesIO()
    c = Canvas(buf, encrypt=pdfencrypt.StandardEncryption("secret"))
    c.drawString(50, 700, "Nobody should read this without the password.")
    c.save()
    locked = load_bytes("locked.pdf", buf.getvalue())
    assert locked.status == "error" and "password-protected" in locked.error


def test_many_uploads_at_once():
    data = _pdf(*[Paragraph(f"Paragraph {i} says that rule {i} applies to all of our offices.", BODY) for i in range(80)])
    with ThreadPoolExecutor(8) as pool:
        assert len(set(pool.map(lambda _: "\f".join(read_pdf(data)), range(40)))) == 1


@pytest.mark.parametrize("demo", ["hr_assistant", "procurement_assistant"])
def test_demo_evidence_is_still_found(demo):
    text = "\n".join(d.text for d in load_folder(DEMOS / demo / "documents"))
    cases = read_json(DEMOS / demo / "artifacts" / "eval_set.json")["cases"]
    quotes = [q for c in cases for q in c["supporting_quotes"] if q]
    assert quotes and [q for q in quotes if not quote_in_text(q, text)] == []
