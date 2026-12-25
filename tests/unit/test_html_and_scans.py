"""Web pages lose their menus, scans become text, and neither can hurt the server."""

from __future__ import annotations

import io
import os
import shutil

import pytest

from anchorty.document_processing import ocr
from anchorty.document_processing.html_text import read_html
from anchorty.document_processing.loaders import load_bytes, load_folder, load_path

PAGE = b"""<!doctype html><html><head><title>Leave rules | Acme</title><style>p{}</style><script>var x = "<p>not text</p>";</script></head><body>
<header><nav><a>Home</a><a>Shop</a></nav></header><div class="cookie" style="display: none">We use cookies</div>
<main><h1>Leave rules</h1><p>Shore staff get <b>24&nbsp;days</b> of paid&#32;leave<br>every year, and part of it may be carried over into the next one.</p>
<ul><li>Ask your manager first</li><li>Then use the portal</li></ul>
<table><tr><th>Grade</th><th>Days</th></tr><tr><td><p>G1</p></td><td>24</td></tr></table><button>Subscribe</button><p hidden>secret</p></main>
<aside>Related posts</aside><footer>(c) Acme</footer></body></html>"""


def test_only_the_readable_part_of_a_page_is_kept():
    text = read_html(PAGE)
    assert text.split("\n\n") == ["## Leave rules", "Shore staff get 24 days of paid leave", "every year, and part of it may be carried over into the next one.",
                                  "- Ask your manager first\n- Then use the portal", "Grade | Days\nG1 | 24"]
    doc = load_bytes("leave.html", PAGE)
    assert doc.ok and doc.kind == "html" and "cookies" not in doc.text


@pytest.mark.parametrize("bad", [b"", b"<p>unclosed <nav> menu <p> still menu", b"<" * 5000, b"</main></div></p>text that is long enough to be read", "<p>Größe über alles, sagt der Chef</p>".encode("latin-1"), b"<svg>" * 3000])
def test_broken_pages_do_not_crash(bad):
    read_html(bad)
    assert load_bytes("x.html", bad).status in ("ok", "empty")


needs_ocr = pytest.mark.skipif(not ocr.available(), reason="rapidocr is not installed")
RULE = "Shore staff are entitled to 24 working days of paid annual leave."


def _picture(lines: list[str], tilt: float = 0.5) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (1500, 160 + 60 * len(lines)), "white")
    draw = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        draw.text((80, 60 + 60 * i), line, fill=(30, 30, 30), font=ImageFont.load_default(34))
    buf = io.BytesIO()
    img.rotate(tilt, fillcolor="white").save(buf, "PNG")
    return buf.getvalue()


def _scanned_pdf(pages: list[bytes]) -> bytes:
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas

    buf = io.BytesIO()
    c = Canvas(buf, pagesize=(595, 842))
    c.drawString(60, 780, "This first page has real text that can be read directly.")
    c.showPage()
    for p in pages:
        c.drawImage(ImageReader(io.BytesIO(p)), 20, 600, 555, 80)
        c.showPage()
    c.save()
    return buf.getvalue()


@needs_ocr
def test_scans_and_photos_are_read_once_and_remembered(tmp_path, monkeypatch):
    (tmp_path / "photo.png").write_bytes(_picture([RULE, "Leave accrues at 2 days per month of service."]))
    (tmp_path / "scan.pdf").write_bytes(_scanned_pdf([_picture([RULE])]))
    assert load_path(tmp_path / "photo.png").status == "empty" and load_path(tmp_path / "photo.png").unread_pages == [1]
    before = load_path(tmp_path / "scan.pdf")
    assert before.ok and before.unread_pages == [2]
    seen = []
    assert ocr.read_scans(tmp_path, lambda name, done, total: seen.append((name, done, total))) == {}
    assert seen == [("photo.png", 1, 2), ("scan.pdf", 2, 2)]
    photo, scan = load_folder(tmp_path)
    assert RULE in photo.text and "2 days per month" in photo.text and "check important numbers" in photo.warnings[0]
    assert [p.number for p in scan.pages] == [1, 2] and RULE in scan.pages[1].text and scan.unread_pages == []
    monkeypatch.setattr(ocr, "_Reader", lambda: pytest.fail("read twice"))
    assert ocr.read_scans(tmp_path) == {}
    ocr.forget(tmp_path, (tmp_path / "photo.png").read_bytes())
    assert load_path(tmp_path / "photo.png").unread_pages == [1]


@needs_ocr
def test_pages_over_the_limit_are_reported(tmp_path):
    (tmp_path / "scan.pdf").write_bytes(_scanned_pdf([_picture([RULE])] * 3))
    assert ocr.read_scans(tmp_path, max_pages=1) == {"scan.pdf": 2}
    assert load_path(tmp_path / "scan.pdf").unread_pages == [3, 4]  # they can still be read later


@needs_ocr
def test_huge_and_broken_pictures_are_refused(monkeypatch):
    monkeypatch.setattr(ocr, "MAX_PIXELS", 1000)
    assert "million pixels" in load_bytes("big.png", _picture(["x"])).error
    assert load_bytes("broken.jpg", b"\xff\xd8\xff not really").status == "error"


@needs_ocr
def test_a_blank_picture_is_empty_not_waiting_for_ever(tmp_path):
    (tmp_path / "blank.png").write_bytes(_picture([]))
    ocr.read_scans(tmp_path)
    doc = load_path(tmp_path / "blank.png")
    assert doc.status == "empty" and doc.unread_pages == []


def test_without_the_reader_scans_are_simply_unreadable(tmp_path, monkeypatch):
    monkeypatch.setattr(ocr, "available", lambda: False)
    shutil.copy(os.path.join(os.path.dirname(__file__), "..", "..", "docs", "screenshots", "01-overview.png"), tmp_path / "a.png")
    assert ocr.read_scans(tmp_path) == {} and load_path(tmp_path / "a.png").status == "empty"


def test_tables_inside_tables_lose_nothing():
    text = read_html(b"<table><tr><td>Grade</td><td><table><tr><td>G1</td><td>24</td></tr></table></td><td>since 2026</td></tr></table>")
    assert "G1 | 24" in text and "Grade | since 2026" in text


def test_page_titles():
    def first(html: str) -> str:
        return read_html(html.encode()).split("\n\n")[0]

    assert first("<title>Home Improvement Guide</title><h2>Home</h2><p>Paint first.</p>") == "## Home Improvement Guide"
    assert first("<title>Leave rules | Acme</title><h1>Leave Rules</h1><p>x</p>") == "## Leave Rules"
    assert first("<body><svg><title>Logo</title></svg><h1>Rules</h1><p>Text of the rules.</p>") == "## Rules"
    assert "Secret" not in read_html(b"<body><div hidden><title>Secret</title></div><h1>Rules</h1><p>Text of the rules.</p>")
    for style in (b"DISPLAY: None", b"color: red; display:\n\tnone"):
        assert "hidden" not in read_html(b'<p style="' + style + b'">hidden words</p><p>shown</p>')


@needs_ocr
def test_one_unreadable_page_does_not_cost_the_others(tmp_path, monkeypatch):
    for name in ("a.png", "b.png"):
        (tmp_path / name).write_bytes(_picture([name]))
    texts = iter([RuntimeError("strange page"), "The second one is fine and long enough."])

    class Reader:
        def text(self, _img) -> str:  # noqa: ANN001
            got = next(texts)
            if isinstance(got, Exception):
                raise got
            return got

    monkeypatch.setattr(ocr, "_Reader", Reader)
    assert ocr.read_scans(tmp_path) == {"a.png": 1}
    a, b = load_folder(tmp_path)
    assert a.unread_pages == [1] and b.ok
    texts = iter(["This time the first one is read as well."])
    assert ocr.read_scans(tmp_path) == {} and all(d.ok for d in load_folder(tmp_path))


@needs_ocr
def test_boxes_without_letters_are_an_empty_page():
    from types import SimpleNamespace

    import numpy as np
    from PIL import Image

    reader = ocr._Reader.__new__(ocr._Reader)
    reader._ocr = lambda _img: SimpleNamespace(boxes=np.zeros((1, 4, 2)), txts=(" ",))
    assert reader.text(Image.new("RGB", (9, 9))) == ""
