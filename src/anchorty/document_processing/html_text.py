"""The readable part of a web page: headings, paragraphs, lists and tables, without menus, scripts and footers.

What is left out can cost an agent an answer, and what is misread can make it a wrong one. So this follows the rules of HTML where
they matter for the text: end tags that may be missing, merged table cells, crossed-out words and raised digits.
"""

from __future__ import annotations

import codecs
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
_REPEATS = 2_000_000  # characters that merged cells may add to a page; far more than any real one needs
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
    return max(1, min(int(value[:4]), _SPAN)) if value and value.isascii() and value.isdigit() else 1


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
        self._repeats = _REPEATS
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
        above, table.below = table.below, {}

        def from_above() -> None:
            """Cells that reach down from an earlier row belong to this one as well."""
            while len(columns) in above:
                left, text = above.pop(at := len(columns))
                columns.append(text)
                if left > 1:
                    table.below[at] = (left - 1, text)

        for cell in row:
            from_above()
            text = "; ".join(re.sub(r"^(- |## )", "", b).replace("\n", " ") for b in cell.blocks)
            self._repeats -= (len(text) + 3) * (cell.columns * cell.rows - 1)
            wide, deep = (cell.columns, cell.rows) if self._repeats > 0 else (1, 1)
            for _ in range(wide):
                if deep > 1:
                    table.below[len(columns)] = (deep - 1, text)
                columns.append(text)
        from_above()
        table.below |= {at: (left - 1, text) for at, (left, text) in above.items() if left > 1}  # this row ended early
        while columns and not columns[-1]:
            columns.pop()
        if columns:
            self._emit(" | ".join(columns))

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
        if tag == "sup":
            self._raised = True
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


_ENCODINGS = re.compile(r"utf-8|cp(125\d|874|866|932|949)|iso8859-\d+|koi8-[ru]|gb18030|big5(hkscs)?|euc_jp|iso2022_jp|mac-(roman|cyrillic)")
_WIDER = {"ascii": "cp1252", "iso8859-1": "cp1252", "iso8859-9": "cp1254", "iso8859-11": "cp874", "tis-620": "cp874", "gb2312": "gb18030", "gbk": "gb18030",
          "shift_jis": "cp932", "euc_kr": "cp949"}  # what browsers read instead, because pages use letters that the named one does not have


def _encoding(name: str) -> str:
    """What a browser takes this name for. Nothing if it is not an encoding for web pages; Python knows some that take forever."""
    name = re.sub(r"^windows-(?=\d+$)", "cp", name.strip().lower().removeprefix("x-"))
    try:
        known = codecs.lookup(name).name
    except (LookupError, ValueError):
        return ""
    known = _WIDER.get(known, known)
    return known if _ENCODINGS.fullmatch(known) else ""


def decode_page(data: bytes, named: str = "") -> str:
    """The text of a page. `named` is the encoding its server gave, which counts more than what the page says about itself."""
    if data[:2] in (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE):
        return data.decode("utf-16", errors="replace")
    m = re.search(rb"charset\s*=\s*[\"']?\s*([\w-]+)", data[:4096], re.I)
    said = [e for e in (_encoding(named), _encoding(m.group(1).decode() if m else "")) if e]
    if b"\x1b$" not in data and b"\x1b(" not in data:  # what makes ISO-2022-JP look like plain ASCII
        said = [e for e in said if e != "iso2022_jp"]
        try:
            return data.decode("utf-8-sig")  # no other encoding looks like this one by accident, so it is right even if the page says otherwise
        except UnicodeDecodeError:
            pass
    text = ""
    for encoding in (*said, "utf-8", "cp1252"):
        text = data.decode(encoding, errors="replace")
        if text.count("\ufffd") * 10 <= len(text) - len(text.encode("ascii", "ignore")):  # a few broken letters among many good ones, and not a guess that fits none
            break
    return text.removeprefix("\ufeff")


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
    r, page, until = _Reader(), decode_page(data), time.monotonic() + _PATIENCE_S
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
