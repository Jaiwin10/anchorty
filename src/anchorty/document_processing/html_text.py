"""The readable part of a web page: headings, paragraphs, lists and tables, without menus, scripts and footers.

What is left out can cost an agent an answer, and what is misread can make it a wrong one. So this follows the rules of HTML where
they matter for the text: end tags that may be missing, merged table cells, crossed-out words and raised digits.
"""

from __future__ import annotations

import re
import time
from collections import Counter
from html.parser import HTMLParser
from typing import NamedTuple

_SKIP = {"script", "style", "noscript", "template", "svg", "nav", "footer", "iframe", "select", "textarea", "head", "canvas", "dialog",
         "del", "s", "strike"}  # crossed out: it no longer applies
_IN_HEAD = {"base", "link", "meta", "title", "style", "script", "noscript", "template"}  # anything else ends <head>, also without </head>
_BLOCK = {"p", "div", "section", "article", "main", "aside", "li", "ul", "ol", "table", "tr", "td", "th", "caption", "blockquote", "pre", "dl", "dt", "dd", "hr",
          "figure", "figcaption", "h1", "h2", "h3", "h4", "h5", "h6", "header", "details", "summary", "address", "form", "fieldset", "legend", "label",
          "nav", "footer", "head", "dialog"}
_VOID = {"br", "hr", "img", "input", "meta", "link", "source", "wbr", "area", "base", "col", "embed", "param", "track"}
_HEADING = {"h1", "h2", "h3", "h4", "h5", "h6"}
_BREAK = "\v"  # a line break in the text, told apart from the ones in the source that mean nothing
_INVISIBLE = dict.fromkeys(map(ord, "\u00ad\u200b\u2060\ufeff"))
_MAX_TABLES = 40  # one inside the other; real pages have two or three
_SPAN = 20  # columns or rows that one cell is repeated for
_PATIENCE_S = 5.0  # an ordinary page takes a few hundredths of a second


class Block(NamedTuple):
    text: str
    main: bool
    article: bool
    form: int  # number of the form it is in, or 0


class _Cell:
    def __init__(self, columns: int = 1, rows: int = 1):
        self.blocks: list[str] = []
        self.columns, self.rows = columns, rows


class _Table:
    def __init__(self) -> None:
        self.row: list[_Cell] | None = None
        self.nested = False  # another table is inside this row
        self.below: dict[int, tuple[int, str]] = {}  # column -> rows still to come, and their text, for cells that reach down


def _span(value: str | None) -> int:
    return min(int(value), _SPAN) if value and value.isascii() and value.isdigit() and int(value[:4]) else 1


class _Reader(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.blocks: list[Block] = []
        self._text: list[str] = []
        self._prefix = ""
        self._skipping: list[str] = []
        self._skipped: Counter[str] = Counter()  # the same tags counted, because looking through a long list for every end tag takes forever
        self._open: Counter[str] = Counter()  # of main, article, headings and pre
        self._form = self._forms = 0
        self._tables: list[_Table] = []
        self._too_deep = 0
        self._in_title = self._raised = False

    # ------------------------------------------------------------- output
    def _flush(self) -> None:
        raw = "".join(self._text).translate(_INVISIBLE)
        self._text = []
        for part in re.split(rf"{_BREAK}\s*{_BREAK}[\s{_BREAK}]*", raw):  # two line breaks make a new paragraph
            lines = [" ".join(line.split()) for line in part.split(_BREAK)]
            text = "\n".join(line for line in lines if line)
            if text:
                self._emit(self._prefix + text)
                self._prefix = ""

    def _emit(self, text: str) -> None:
        """Into the table cell this is in, or onto the page."""
        for table in reversed(self._tables):
            if table.row is not None:
                if not table.row:
                    table.row.append(_Cell())
                table.row[-1].blocks.append(text)
                return
        self.blocks.append(Block(text, self._open["main"] > 0, self._open["article"] > 0, self._form))

    def _end_row(self) -> None:
        table = self._tables[-1]
        row, table.row = table.row, None
        if row is None:
            return
        filled = [c for c in row if c.blocks]
        if table.nested or len(filled) < 2 and not table.below or any(len(c.blocks) > 4 or sum(map(len, c.blocks)) > 600 for c in filled):
            table.below = {}
            for cell in filled:  # a table that only arranges the page, or a title across all columns
                for text in cell.blocks:
                    self._emit(text)
            return
        columns: list[str] = []
        for cell in [*row, None]:
            while len(columns) in table.below:  # a cell from a row above belongs to this row as well
                left, text = table.below.pop(at := len(columns))
                columns.append(text)
                if left > 1:
                    table.below[at] = (left - 1, text)
                    if cell is None and at + 1 not in table.below:
                        break
            if cell is None:
                break
            text = "; ".join(re.sub(r"^(- |## )", "", b).replace("\n", " ") for b in cell.blocks)
            for _ in range(cell.columns):
                if cell.rows > 1:
                    table.below[len(columns)] = (cell.rows - 1, text[:200])
                columns.append(text)
        if any(columns):
            self._emit(" | ".join(columns).rstrip(" |"))

    # -------------------------------------------------------------- input
    def _unwanted(self, tag: str, a: dict[str, str | None]) -> bool:
        if tag == "button":  # often holds the question of an answer that folds out
            return not (any(self._open[h] for h in _HEADING) or "aria-expanded" in a or "aria-controls" in a)
        if tag == "aside":  # a note within the text belongs to it, a sidebar does not
            return not (self._open["main"] or self._open["article"])
        if tag in _SKIP or a.get("role") in ("navigation", "banner", "contentinfo", "search"):
            return True
        if a.get("role") in ("region", "tabpanel") or a.get("hidden") == "until-found":
            return False  # folded away, but one click shows it
        return "hidden" in a or a.get("aria-hidden") == "true" or "display:none" in "".join((a.get("style") or "").lower().split())

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "body" or (self._skipping == ["head"] and tag not in _IN_HEAD):
            self._skipping, self._skipped, self._in_title = [], Counter(), False
        if tag == "title" and not self.title and all(t == "head" for t in self._skipping[:2]):
            self._in_title = True
        a = dict(attrs)
        if self._skipping or (tag not in _VOID and self._unwanted(tag, a)):
            if not self._skipping:
                if tag in _BLOCK:
                    self._flush()
                else:
                    self._text.append(" ")
            if tag not in _VOID:
                self._skipping.append(tag)
                self._skipped[tag] += 1
            return
        self._raised = tag == "sup"
        if tag == "br":
            self._text.append(_BREAK)
            return
        if tag not in _BLOCK:
            return
        self._flush()
        if tag in ("main", "article", "pre") or tag in _HEADING:
            self._open[tag] += 1
        if tag in _HEADING:
            self._prefix = "## "
        elif tag == "li":
            self._prefix = "- "
        elif tag == "form" and not self._form:
            self._forms += 1
            self._form = self._forms
        elif tag == "table":
            if self._tables:
                self._tables[-1].nested = True
            if len(self._tables) < _MAX_TABLES:
                self._tables.append(_Table())
            else:
                self._too_deep += 1
        elif tag in ("tr", "td", "th") and self._tables and not self._too_deep:
            table = self._tables[-1]
            if tag == "tr":
                self._end_row()
                table.row, table.nested = [], False
            else:
                if table.row is None:
                    table.row = []
                table.row.append(_Cell(_span(a.get("colspan")), _span(a.get("rowspan"))))

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        if self._skipping:
            if self._skipped[tag]:  # tags inside it that were never closed end with it
                while True:
                    last = self._skipping.pop()
                    self._skipped[last] -= 1
                    if last == tag:
                        break
            return
        if tag == "sup":
            self._raised = False
        if tag not in _BLOCK:
            return
        self._flush()
        if self._open[tag]:
            self._open[tag] -= 1
        if tag in ("li", "ul", "ol") or tag in _HEADING:
            self._prefix = ""
        elif tag == "form":
            self._form = 0
        elif tag == "table" and self._too_deep:
            self._too_deep -= 1
        elif tag in ("tr", "table") and self._tables and not self._too_deep:
            self._end_row()
            if tag == "table":
                self._tables.pop()

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        elif not self._skipping:
            if self._raised and data[:1].isdigit() and self._text and self._text[-1][-1:].isdigit():
                data = "^" + data  # 10 to the power of 6, or a footnote, but never 106
            self._raised = False
            self._text.append(data.replace("\n", _BREAK) if self._open["pre"] else data)

    def finish(self) -> list[Block]:
        self.close()
        self._flush()
        while self._tables:
            self._end_row()
            self._tables.pop()
        return self.blocks


def _decode(data: bytes) -> str:
    m = re.search(rb"charset=[\"']?([\w-]+)", data[:2048], re.I)
    named = m.group(1).decode().lower() if m else "utf-8-sig"
    for encoding in ("cp1252" if named in ("iso-8859-1", "latin1", "latin-1", "ascii", "us-ascii") else named, "utf-8-sig", "cp1252"):  # as browsers do
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("latin-1")


def _says_the_same(heading: str, title: str) -> bool:
    """"Leave rules" and "Leave rules | Acme", but not "Home" and "Home Improvement Guide"."""
    parts = [title, *re.split(r"\s+[|·•–—:-]+\s+", title)]
    return heading.lower() in [p.strip().lower() for p in parts]


def _worth_reading(blocks: list[Block]) -> list[str]:
    """Only the main part, if the page says which one that is, and no small forms such as a search or a newsletter."""
    def size(some: list[Block]) -> int:
        return sum(len(b.text) for b in some)

    forms: Counter[int] = Counter()
    for b in blocks:
        forms[b.form] += len(b.text)
    rest = [b for b in blocks if not b.form or forms[b.form] >= 300]  # some websites put the whole page into one form
    if size(rest) >= 200:
        blocks = rest
    main, article = [b for b in blocks if b.main], [b for b in blocks if b.article]
    if size(main) >= 200:
        blocks = main
    elif size(article) >= max(200, size(blocks) / 2):  # small ones are often only teasers for other pages
        blocks = article
    return [b.text for b in blocks]


def _kind(text: str) -> str:
    return "item" if text.startswith("- ") else "row" if " | " in text else ""


def read_html(data: bytes) -> str:
    r, page, until = _Reader(), _decode(data), time.monotonic() + _PATIENCE_S
    for at in range(0, len(page), 50_000):
        r.feed(page[at : at + 50_000])
        if time.monotonic() > until:
            raise ValueError("this page is too tangled to read")
    blocks = _worth_reading(r.finish())
    title = " ".join(r.title[:500].split())
    if title and not any(b.startswith("## ") and _says_the_same(b[3:], title) for b in blocks[:3]):
        blocks.insert(0, f"## {title}")
    out: list[str] = []
    last = ""
    for b in blocks:  # rows and list items stay together, everything else is a paragraph of its own
        if b != last:
            out.append(("\n" if _kind(b) and _kind(b) == _kind(last) else "\n\n") + b)
        last = b
    return "".join(out).strip("\n")
