"""Text of a PDF, paragraph by paragraph, read with PDFium (the engine in Chrome; BSD/Apache licensed).

PDFium gives lines and where they are on the page. A PDF does not say which lines belong together, so paragraphs are put
back together here from the distances between lines. Lines keep the order in which the document lists them, which for
pages with columns is the order in which they are read.
"""

from __future__ import annotations

import ctypes
import itertools
import math
import re
import statistics
import threading
import unicodedata
from dataclasses import dataclass

import pypdfium2 as pdfium
import pypdfium2.raw as raw

_LOCK = threading.Lock()  # PDFium must not be used by two threads at once
_BROKEN_WORD = "\ufffe"  # PDFium's mark for a hyphen at the end of a line
_WORD = re.compile(rf"[\w{_BROKEN_WORD}]+(?:-[\w{_BROKEN_WORD}]+)*")
_BREAK = re.compile(rf"(\S*[^\s{_BROKEN_WORD}]){_BROKEN_WORD}\s*([^\s{_BROKEN_WORD}]+)(\S*)")
_NUMBERED = re.compile(r"(?:\(?\w{1,4}[.)]|\W)\s")  # "2. ", "(a) " or a bullet: the gap behind it is not a table's
_SCAN_PIXELS = 400_000  # a page scanned as coarsely as a screen has 500,000
_MANY = 5000  # drawings on a page; nobody waits for more to be looked at one by one
ROW_GAP = 1.2  # a gap wider than this many letter heights separates table cells, not words


class PasswordProtectedError(ValueError):
    pass


@dataclass
class _Line:
    text: str
    left: float
    right: float
    base: float  # height of the writing line above the bottom of the page
    size: float
    fonts: tuple[str, str]  # at its start and at its end
    row: bool  # text with wide gaps in it: a table row, not a sentence


def _lines(page: pdfium.PdfPage) -> list[_Line]:
    textpage = page.get_textpage()
    try:
        out, start = [], 0
        full = textpage.get_text_range(errors="replace") if textpage.count_chars() else ""
        # a word broken at the end of a line has its mark there but no line break, so split behind the mark as well
        for piece in re.split(rf"\n|(?<={_BROKEN_WORD})", full):
            text = piece.strip()
            if text and (line := _line(textpage, text, start + piece.index(text[0]))):
                out.append(line)
            start += len(piece) + (not piece.endswith(_BROKEN_WORD))
        return out
    finally:
        textpage.close()


def _line(textpage: pdfium.PdfTextPage, text: str, start: int) -> _Line | None:
    sides = [ctypes.c_double() for _ in range(4)]
    spans = []
    for i in range(max(0, raw.FPDFText_CountRects(textpage, start, len(text)))):
        if raw.FPDFText_GetRect(textpage, i, *(ctypes.byref(x) for x in sides)):
            spans.append((sides[0].value, sides[2].value))
    if not spans:
        return None
    x, y = ctypes.c_double(), ctypes.c_double()
    raw.FPDFText_GetCharOrigin(textpage, start, ctypes.byref(x), ctypes.byref(y))
    # the height of the font, not of these letters: "nose" and "Lady" are equally large
    box = raw.FS_RECTF()
    raw.FPDFText_GetLooseCharBox(textpage, start, ctypes.byref(box))
    size = max(abs(box.top - box.bottom), 1.0)
    spans.sort()
    reach, wide = spans[0][1], False
    for i, (left, right) in enumerate(spans[1:]):
        wide = wide or (left - reach > ROW_GAP * size and not (i == 0 and _NUMBERED.match(text)))
        reach = max(reach, right)
    return _Line(text, spans[0][0], reach, y.value, size, (_font(textpage, start), _font(textpage, start + len(text) - 1)), wide)


def _font(textpage: pdfium.PdfTextPage, index: int) -> str:
    buffer = ctypes.create_string_buffer(128)
    raw.FPDFText_GetFontInfo(textpage, index, buffer, 128, None)
    return buffer.value.decode(errors="replace")


def _heading_above(last: _Line, line: _Line) -> bool:
    """A line wholly in one font followed by text in another, or in another size."""
    return not 0.92 < line.size / last.size < 1.09 or (last.fonts[0] == last.fonts[1] != line.fonts[0] and line.fonts[0] == line.fonts[1])


def _ends_paragraph(last: _Line, line: _Line, right: float) -> bool:
    """A sentence that ends early although the next word would still have fitted on its line."""
    first_word = len(line.text.split()[0]) * 0.55 * line.size
    return last.text[-1] in ".:!?" and right - last.right > first_word + line.size and not line.text[0].islower()


def _same_row(a: _Line, b: _Line) -> bool:
    return abs(a.base - b.base) < 0.4 * min(a.size, b.size)


def _paragraphs(lines: list[_Line]) -> list[str]:
    """Lines at the usual distance from each other form a paragraph. A table row stays on its own."""
    if not lines:
        return []
    steps = [a.base - b.base for a, b in zip(lines, lines[1:], strict=False)]
    size = statistics.median(x.size for x in lines)
    usual = [s for s in steps if 0.7 * size < s < 2.2 * size]
    spacing = statistics.median(usual) if usual else 1.3 * size
    blocks: list[list[_Line]] = [[lines[0]]]
    for line in lines[1:]:
        last = blocks[-1][-1]
        if _same_row(last, line) and line.left >= last.right - 1:
            line.row = last.row = last.row or line.row or line.left - last.right > ROW_GAP * line.size
            blocks[-1].append(line)
            continue
        step = last.base - line.base
        close = 0 < step <= 1.2 * spacing * max(1.0, line.size / size)  # large type has its lines further apart
        if last.row and not line.row and close and line.left > min(x.left for x in blocks[-1]) + line.size:
            blocks[-1].append(line)  # the second line of a table cell further to the right
            continue
        together = (
            not line.row and not last.row and close
            and line.left <= max(x.right for x in blocks[-1]) and line.right >= min(x.left for x in blocks[-1])  # not the next column
            and not (len(blocks[-1]) == 1 and _heading_above(last, line))
            and not _ends_paragraph(last, line, max(x.right for x in blocks[-1]))
            and 0.75 < line.size / last.size < 1.33
        )
        if together:
            blocks[-1].append(line)
        else:
            blocks.append([line])
    return [" ".join(x.text for x in b) for b in blocks]


def _clean(text: str) -> str:
    """Ligatures become letters and white space is evened out."""
    return " ".join(unicodedata.normalize("NFKC", text).split())


def _mend(pages: list[str]) -> list[str]:
    """Rejoin words broken at the end of a line. "compre-/hensive" loses its hyphen, "carried-/forward" and addresses keep it.
    The document itself is the dictionary: what it writes unbroken elsewhere decides."""
    known = {w.lower() for page in pages for w in _WORD.findall(page) if _BROKEN_WORD not in w}
    known |= {part for w in known for part in w.split("-")}

    def join(m: re.Match) -> str:
        before, after, tail = m.group(1), m.group(2), m.group(3)
        whole = re.split(r"[^\w-]", before)[-1].lower()
        next_ = re.split(r"[^\w-]", after)[0].lower()
        first = whole.rsplit("-", 1)[-1]
        if f"{whole}{next_}" in known:
            hyphen = ""
        elif f"{whole}-{next_}" in known or "@" in before or "//" in before or "." in after.rstrip(".") or re.search(r"[\d_/]$", before) or not after[:1].islower():
            hyphen = "-"
        else:
            hyphen = "-" if len(first) > 2 and len(next_) > 2 and first in known and next_ in known else ""
        return f"{before}{hyphen}{after}{tail}"

    out = []
    for page in pages:
        while _BROKEN_WORD in page:  # one word can be broken twice
            mended = _BREAK.sub(join, page)
            page = mended if mended != page else page.replace(_BROKEN_WORD, "-")
        out.append(page)
    return out


def read_pdf(data: bytes) -> list[str]:
    """One string per page, paragraphs separated by blank lines. A page without text gives an empty string."""
    with _LOCK:
        try:
            pdf = pdfium.PdfDocument(data)
        except pdfium.PdfiumError as exc:
            if "password" in str(exc).lower():
                raise PasswordProtectedError("PDF is password-protected") from exc
            raise
        try:
            pages = []
            for i in range(len(pdf)):
                page = pdf[i]
                pages.append("\n\n".join(_clean(p) for p in _paragraphs(_lines(page)) if p.strip()))
                page.close()
            return _mend(pages)
        finally:
            pdf.close()


def what_is_on(data: bytes, numbers: list[int]) -> dict[int, str]:
    """For pages with few words or none: "picture" if one may hold more to read, "nothing" if the page is blank, otherwise "something".
    Rather one page too many: looking at it again costs a second, but a scan that is taken for a page of text is lost."""
    found = {}
    with _LOCK:
        pdf = pdfium.PdfDocument(data)
        try:
            for n in numbers:
                page = pdf[n - 1]
                width, height = page.get_size()
                things, pixels, covered = max(0, raw.FPDFPage_GetAnnotCount(page)), 0, 0.0
                for thing in itertools.islice(page.get_objects(), _MANY):
                    things += 1
                    if thing.type != raw.FPDF_PAGEOBJ_IMAGE:
                        continue
                    try:
                        pixels += math.prod(thing.get_px_size())
                        left, bottom, right, top = thing.get_bounds()
                        covered += (right - left) * (top - bottom)
                    except pdfium.PdfiumError:  # damaged, but maybe not for whoever draws the page
                        pixels = _SCAN_PIXELS
                big = pixels >= _SCAN_PIXELS or covered >= 0.5 * width * height or things >= _MANY  # sizes on the page are wrong for nested pictures
                found[n] = "nothing" if not things else "picture" if big else "something"
                page.close()
            return found
        finally:
            pdf.close()


def render_page(data: bytes, number: int, long_side: int):  # noqa: ANN201
    """Page `number` (from 1) as a picture, for pages that are only a picture anyway."""
    with _LOCK:
        pdf = pdfium.PdfDocument(data)
        try:
            page = pdf[number - 1]
            width, height = page.get_size()
            scale = min(200 / 72, long_side / max(width, height, 1))
            return page.render(scale=scale).to_pil().convert("RGB")
        finally:
            pdf.close()
