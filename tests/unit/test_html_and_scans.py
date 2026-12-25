"""Web pages lose their menus, scans become text, and neither can hurt the server."""

from __future__ import annotations

import io
import os
import shutil
import time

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
    assert text.split("\n\n") == ["## Leave rules", "Shore staff get 24 days of paid leave\nevery year, and part of it may be carried over into the next one.",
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
    assert text.split("\n\n") == ["Grade", "G1 | 24", "since 2026"]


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
def test_a_scan_with_the_name_of_an_app_on_it_is_still_a_scan(tmp_path):
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas

    buf = io.BytesIO()
    c = Canvas(buf, pagesize=(595, 842))
    for line in (RULE, "Sick leave is 14 days with a medical certificate."):
        c.drawImage(ImageReader(io.BytesIO(_picture([line] + [""] * 30, tilt=0))), 0, 20, 595, 822)
        c.drawString(230, 8, "Scanned with CamScanner")
        c.showPage()
    c.drawString(60, 780, "Thank you.")  # few words, but no scan
    c.drawImage(ImageReader(io.BytesIO(_picture([""]))), 60, 600, 90, 40)
    c.save()
    (tmp_path / "phone.pdf").write_bytes(buf.getvalue())
    before = load_path(tmp_path / "phone.pdf")
    assert before.unread_pages == [1, 2] and [p.text for p in before.pages] == ["Scanned with CamScanner"] * 2 + ["Thank you."]
    ocr.read_scans(tmp_path)
    after = load_path(tmp_path / "phone.pdf")
    assert after.unread_pages == [] and "24 working days" in after.pages[0].text and "14 days" in after.pages[1].text
    assert after.sha256 != before.sha256  # so the search index, the tests and everything else made from it are made again


def _pages(*draw) -> bytes:  # noqa: ANN002
    from reportlab.pdfgen.canvas import Canvas

    buf = io.BytesIO()
    c = Canvas(buf, pagesize=(595, 842))
    for page in draw:
        page(c)
        c.showPage()
    c.save()
    return buf.getvalue()


def _photo(c, size=(1240, 1754), where=(0, 0, 595, 842)) -> None:  # noqa: ANN001
    from PIL import Image
    from reportlab.lib.utils import ImageReader

    c.drawImage(ImageReader(Image.new("RGB", size, "white")), *where)


def test_which_pages_are_scans():
    def words(c) -> None:  # noqa: ANN001
        c.drawString(60, 780, "Scanned with CamScanner")

    def nested(c) -> None:  # noqa: ANN001 - a picture in a form that is moved and made larger, as some scanners write it
        c.beginForm("sheet")
        _photo(c, where=(0, 0, 1, 1))
        c.endForm()
        c.scale(595, 842)
        c.doForm("sheet")
        c.scale(1 / 595, 1 / 842)
        words(c)

    def strips(c) -> None:  # noqa: ANN001
        for i in range(8):
            _photo(c, (1240, 220), (0, i * 105, 595, 105))
        words(c)

    def coarse(c) -> None:  # noqa: ANN001
        _photo(c, (595, 600))
        words(c)

    def logo(c) -> None:  # noqa: ANN001
        _photo(c, (400, 300), (20, 20, 80, 60))
        words(c)

    def note(c) -> None:  # noqa: ANN001 - nothing but an annotation, which can be a scan that was stamped onto the page
        c.textAnnotation("seen", Rect=(50, 50, 90, 90))

    doc = load_bytes("x.pdf", _pages(_photo, nested, strips, coarse, note, lambda c: c.line(0, 0, 99, 99), logo, words, lambda c: None))
    assert doc.unread_pages == [1, 2, 3, 4, 5, 6] and "page 9 is empty" in doc.warnings


@needs_ocr
def test_pages_that_failed_before_do_not_hold_up_the_others(tmp_path, monkeypatch):
    broken, good = _pages(*[_photo] * 3), _pages(_photo, _photo, lambda c: None)
    (tmp_path / "a.pdf").write_bytes(broken)
    (tmp_path / "b.pdf").write_bytes(good)
    ocr._save(ocr._cache(tmp_path, ocr.sha256_bytes(broken)), {-1: "", -2: "", -3: ""})
    monkeypatch.setattr(ocr, "_Reader", lambda: type("R", (), {"text": lambda _self, _img: "The contract runs for two years and ends by itself."})())
    ocr.read_scans(tmp_path, max_pages=2)
    assert load_path(tmp_path / "b.pdf").unread_pages == [] and load_path(tmp_path / "a.pdf").unread_pages == [1, 2, 3]


def test_what_was_typed_is_never_replaced_by_what_was_seen(tmp_path):
    def slide(c) -> None:  # noqa: ANN001
        _photo(c)
        c.drawString(60, 780, "Hotline 0800 100 200")

    data = _pages(slide, slide)
    (tmp_path / "deck.pdf").write_bytes(data)
    ocr._save(ocr._cache(tmp_path, ocr.sha256_bytes(data)), {1: "ACME Hotline 0800 1O0 200", 2: "Closed on Mondays.\nHotline 0800 1O0 200"})
    assert [p.text for p in load_path(tmp_path / "deck.pdf").pages] == ["Hotline 0800 100 200\n\nACME Hotline 0800 1O0 200", "Hotline 0800 100 200\n\nClosed on Mondays."]


@pytest.mark.parametrize(("typed", "seen", "new"), [
    ("Scanned with CamScanner", "Closed on Mondays.\n\nScannedwith Cam Scanner", "Closed on Mondays."),
    ("Page 1 of 9\nHotline 0800 100 200", "Fee 10 EUR\nPage l of 9\nHotline 08001O0200", "Fee 10 EUR"),
    ("Annual leave: 24 days", "Annual leave: 27 days", "Annual leave: 27 days"),  # looks alike and says something else
    ("Interest 1.5 % per year", "Interest 15 % per year", "Interest 15 % per year"),
    ("3", "Notice period: 3 months\n3", "Notice period: 3 months"),  # nothing is ever cut out of a line
    ("Annual leave", "Annual leave 27 days", "Annual leave 27 days"),
    ("", "24 days\n\n25 days", "24 days\n\n25 days"),
    ("Our values", "", ""),
])
def test_what_is_typed_and_seen_counts_once(typed, seen, new):
    from anchorty.document_processing.loaders import _only_seen

    assert _only_seen(seen, typed) == new


@needs_ocr
def test_pages_without_any_text_are_read_first(tmp_path, monkeypatch):
    def slide(c) -> None:  # noqa: ANN001
        _photo(c)
        c.drawString(60, 780, "Our values")

    (tmp_path / "a-deck.pdf").write_bytes(_pages(*[slide] * 5))
    (tmp_path / "b-contract.pdf").write_bytes(_pages(_photo, _photo))
    monkeypatch.setattr(ocr, "_Reader", lambda: type("R", (), {"text": lambda _self, _img: "The contract runs for two years and ends by itself."})())
    assert ocr.read_scans(tmp_path, max_pages=3) == {"a-deck.pdf": 4}
    assert load_path(tmp_path / "b-contract.pdf").unread_pages == [] and load_path(tmp_path / "a-deck.pdf").unread_pages == [2, 3, 4, 5]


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
    (tmp_path / "c.png").write_bytes(_picture(["c"]))
    texts = iter([RuntimeError("strange page"), RuntimeError("again")])
    sha = ocr.sha256_bytes((tmp_path / "c.png").read_bytes())
    assert [ocr.read_scans(tmp_path) for _ in range(2)] == [{"c.png": 1}] * 2 and ocr.failed(tmp_path, sha) == {1}
    texts = iter(["It worked the third time, and nothing was lost."])
    assert ocr.read_scans(tmp_path) == {} and load_path(tmp_path / "c.png").ok and ocr.failed(tmp_path, sha) == set()


@needs_ocr
def test_boxes_without_letters_are_an_empty_page():
    from types import SimpleNamespace

    import numpy as np
    from PIL import Image

    reader = ocr._Reader.__new__(ocr._Reader)
    reader._ocr = lambda _img: SimpleNamespace(boxes=np.zeros((1, 4, 2)), txts=(" ",))
    assert reader.text(Image.new("RGB", (9, 9))) == ""


LONG = "Shore staff get 24 days of paid annual leave in every calendar year, and part of it may be carried over into the next one. " * 2


@pytest.mark.parametrize("page", [
    f"<html><head><title>Leave</title><body><p>{LONG}</p></body></html>",  # </head> may be left out
    f"<html><head><title>Leave</title><meta charset=utf-8><p>{LONG}",  # and so may <body>
    f"<body><form id=aspnetForm><input type=hidden><div role=search>Find</div><p>{LONG}</p></form></body>",  # one form around the whole page
    f"<body><p>{LONG}</p><form><label>Your email</label><input><button>Send</button></form></body>",
    f"<body><p>{LONG}</p><article>A teaser for another page</article></body>",
    f"<body><main><p>{LONG}</p></main><form><p>{LONG[:90]}</p></form></body>",
])
def test_the_text_of_a_page_is_found_however_it_is_built(page):
    text = read_html(page.encode())
    assert " ".join(LONG.split()) in text
    assert not any(noise in text for noise in ("Your email", "Send", "Find"))


def test_a_short_page_in_a_form_is_still_a_page():
    assert read_html(b"<form><p>The canteen is closed on Fridays.</p></form>") == "The canteen is closed on Fridays."


def test_answers_that_fold_out_keep_their_questions():
    page = b"""<main><h3><button>How many days do I get?</button></h3><div role="region" hidden><p>24 days a year.</p></div>
    <button aria-expanded="false">Can I carry them over?</button><div hidden="until-found">Up to 5 days.</div><button>Print</button><aside>Ask HR if unsure.</aside></main>"""
    assert read_html(page).split("\n\n") == ["## How many days do I get?", "24 days a year.", "Can I carry them over?", "Up to 5 days.", "Ask HR if unsure."]


@pytest.mark.parametrize(("html", "text"), [
    ("Annual leave: <del>22</del> <s>23</s> 24 days", "Annual leave: 24 days"),  # crossed out no longer applies
    ("24<sup>1</sup> days", "24^1 days"),  # a footnote, and not 241 days
    ("24<sup class=note><a href='#1'>1</a></sup> days", "24^1 days"),
    ("10<sup>6</sup>", "10^6"),
    ("the 24<sup>th</sup> of May, 30 m<sup>2</sup>", "the 24th of May, 30 m2"),
    ("Urlaubs&shy;anspruch", "Urlaubsanspruch"),
    ("one<br>two<br><br>three", "one\ntwo\n\nthree"),
    ("<pre>a = 1\nb = 2</pre>", "a = 1\nb = 2"),
    ("<ul><li>one<li>two<ul><li>three</ul></ul>after", "- one\n- two\n- three\n\nafter"),
    ("Click <svg><title>arrow</title></svg> here", "Click here"),
])
def test_words_mean_what_they_mean_on_the_page(html, text):
    assert read_html(html.encode()) == text


def test_tables():
    def rows(html: str) -> list[str]:
        return read_html(html.encode()).split("\n")

    assert rows("<table><tr><th>Grade<th>Days<tr><td>G1<td>24<tr><td>G2<td>26</table>") == ["Grade | Days", "G1 | 24", "G2 | 26"]  # no end tags at all
    assert rows("<table><tr><th rowspan=2>Grade<th colspan=2>Leave<tr><th>Paid<th>Unpaid<tr><td rowspan=2>G1<td>24<td>5<tr><td>25<td>6<tr><td>G2<td><td>7</table>") == [
        "Grade | Leave | Leave", "Grade | Paid | Unpaid", "G1 | 24 | 5", "G1 | 25 | 6", "G2 |  | 7"]  # merged cells keep every number with its grade
    assert rows("<table><tr><td>G1<td>24 days<p>pro rata</p><td><ul><li>a<li>b</ul></table>") == ["G1 | 24 days; pro rata | a; b"]
    condition = "only after twelve months of service, " * 9 + "unless the contract says otherwise"
    assert rows(f"<table><tr><td rowspan=2>{condition}<td>24<tr><td>25</table>") == [f"{condition} | 24", f"{condition} | 25"]  # never cut short
    assert rows("<table><tr><td>A<td rowspan=3>x<tr><td>B<tr><td>C<td>y</table>") == ["A | x", "B | x", "C | x | y"]
    assert rows("<table><tr><td>A<td>B<td rowspan=3>x<tr><td>C<tr><td>D<td>E</table>") == ["A | B | x", "", "C", "", "D | E | x"]  # a row that ends early
    assert rows("<table><tr><td>Ratio |<td>a |<tr><td>1<td><td></table>") == ["Ratio | | a |", "", "1"]
    assert rows(f"<table><tr><td rowspan={'9' * 5000}>G1<td colspan=0>24<tr><td>25</table>") == ["G1 | 24", "G1 | 25"]
    layout = read_html(f"<table><tr><td><p>Menu</p><td><h1>Leave</h1><p>{LONG}</p><p>{LONG}</p><table><tr><td>G1<td>24</table></table>".encode())
    assert "## Leave\n\n" in layout and "\n\nG1 | 24" in layout  # a table that only arranges the page


@pytest.mark.parametrize("page", [b"<ul>" + b"<li>x<li>y" * 60_000, b"<svg>" + b"<b>" * 60_000 + b"</i>" * 60_000, b"<table>" * 60_000 + b"x<p>" * 60_000,
                                  b"<table><tr><td rowspan=99999 colspan=99999>" + b"y" * 600 + b"<tr><td>x<td>y" * 30_000,
                                  b"<table>" + (b"<tr>" + (b"<td rowspan=20 colspan=20>" + b"y" * 90) * 6) * 3000,
                                  b"<table>" + (b"<tr>" + b"<td rowspan=20 colspan=20>" * 300 + b"<td rowspan=20>x") * 60,
                                  b"<meta charset=punycode>" + b"\xff" + b"a-b" * 200_000])
def test_hostile_pages_do_not_hold_up_the_server(page):
    start = time.perf_counter()
    text = read_html(page)
    assert time.perf_counter() - start < 4 and len(text) < 12_000_000


def test_a_page_that_takes_too_long_is_refused(monkeypatch):
    from anchorty.document_processing import html_text

    monkeypatch.setattr(html_text, "_PATIENCE_S", -1)
    assert load_bytes("x.html", LONG.encode()).status == "error"


@pytest.mark.parametrize(("page", "text"), [
    ('<meta charset="iso-8859-1"><p>“24 days” – not more</p>'.encode("cp1252"), "“24 days” – not more"),
    ('<meta http-equiv="Content-Type" content="text/html; charset=windows-1251"><p>24 дня отпуска</p>'.encode("cp1251"), "24 дня отпуска"),
    ('<meta charset="shift_jis"><p>年次有給休暇は24日</p>'.encode("shift_jis"), "年次有給休暇は24日"),
    ('<meta charset="iso-2022-jp"><p>年次有給休暇は24日</p>'.encode("iso2022_jp"), "年次有給休暇は24日"),
    ('<meta charset="iso-8859-1"><p>Größe – 24 Tage</p>'.encode(), "Größe – 24 Tage"),  # says one thing and is another
    (b'<meta charset="utf-16"><p>24 days</p>', "24 days"),
    ("<p>24 days</p>".encode("utf-16"), "24 days"),
    (b"\xef\xbb\xbf<p>24 days</p>", "24 days"),
    (("<p>" + "Größe – 24 Tage. " * 200).encode() + b"\xff</p>", ("Größe – 24 Tage. " * 200 + "\ufffd").strip()),  # one broken letter
    ('<meta charset="unheard-of"><p>Größe</p>'.encode("cp1252"), "Größe"),
    (("<div></div>" * 4000 + "<p>10–20 days</p>").encode("cp1252"), "10–20 days"),  # one letter that is not ASCII on a long page
    (('<meta charset="utf-8">' + "<div></div>" * 4000 + "<p>10–20 days</p>").encode("cp1252"), "10–20 days"),
    ('<meta charset="tis-620"><p>วันลา 24 วัน</p>'.encode("cp874"), "วันลา 24 วัน"),
    ('<meta charset="windows-874"><p>วันลา 24 วัน</p>'.encode("cp874"), "วันลา 24 วัน"),
    ('<meta charset="x-sjis"><p>①年次有給休暇は24日</p>'.encode("cp932"), "①年次有給休暇は24日"),
    ('<meta charset="gb2312"><p>年假二十四天，朱镕基</p>'.encode("gbk"), "年假二十四天，朱镕基"),
    ('<meta charset="iso-2022-jp"><p>10–20 days, 24日</p>'.encode(), "10–20 days, 24日"),  # already turned into UTF-8 when it was fetched
])
def test_encodings_are_read_as_a_browser_would(page, text):
    assert read_html(page) == text


def test_a_text_file_from_an_older_windows_program_keeps_its_dashes():
    doc = load_bytes("leave.txt", "Leave is 10–20 days, “pro rata”.".encode("cp1252"))
    assert doc.text == "Leave is 10–20 days, “pro rata”." and doc.warnings
    assert load_bytes("leave.txt", b"\xef\xbb\xbfLeave is 24 days.").text == "Leave is 24 days."
