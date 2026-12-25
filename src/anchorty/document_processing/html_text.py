"""The readable part of a web page: headings, paragraphs, lists and tables, without menus, scripts and footers."""

from __future__ import annotations

import re
from html.parser import HTMLParser

_SKIP = {"script", "style", "noscript", "template", "svg", "nav", "footer", "aside", "form", "button", "iframe", "select", "head", "canvas", "dialog"}
_BLOCK = {"p", "div", "section", "article", "main", "li", "ul", "ol", "table", "tr", "blockquote", "pre", "dl", "dt", "dd", "br", "hr", "figure", "figcaption",
          "h1", "h2", "h3", "h4", "h5", "h6", "header", "caption", "details", "summary", "address"}
_VOID = {"br", "hr", "img", "input", "meta", "link", "source", "wbr", "area", "base", "col", "embed", "param", "track"}


class _Reader(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.blocks: list[tuple[bool, str]] = []  # (inside <main> or <article>, text)
        self._text: list[str] = []
        self._skipping: list[str] = []
        self._main = 0
        self._rows: list[list[str]] = []  # the table rows we are inside of; tables can sit inside cells
        self._in_title = False

    def _flush(self, prefix: str = "") -> None:
        text = " ".join("".join(self._text).split())
        self._text = []
        if not text:
            return
        if self._rows:
            self._rows[-1].append(text)
        else:
            self.blocks.append((self._main > 0, prefix + text))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "title" and not self.title and all(t == "head" for t in self._skipping):
            self._in_title = True
        a = dict(attrs)
        hidden = "hidden" in a or a.get("aria-hidden") == "true" or a.get("role") in ("navigation", "banner", "contentinfo") or "display:none" in (a.get("style") or "").replace(" ", "").lower()
        if self._skipping:
            if tag not in _VOID:
                self._skipping.append(tag)
            return
        if tag in _SKIP or (hidden and tag not in _VOID):
            self._flush()
            self._skipping.append(tag)
            return
        if tag in ("main", "article"):
            self._flush()
            self._main += 1
        elif tag == "tr":
            self._flush()
            self._rows.append([])
        elif tag in _BLOCK and not self._rows:
            self._flush()
        elif tag in _BLOCK:
            self._text.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        if self._skipping:
            if tag in self._skipping:  # tolerate tags that were never closed
                while self._skipping.pop() != tag:
                    pass
            return
        if tag in ("td", "th"):
            self._flush()
        elif tag == "tr":
            self._flush()
            cells = self._rows.pop() if self._rows else []
            if cells:
                self.blocks.append((self._main > 0, " | ".join(cells)))
        elif re.fullmatch(r"h[1-6]", tag):
            self._flush("## ")
        elif tag == "li":
            self._flush("- ")
        elif tag in _BLOCK and not self._rows:
            self._flush()
        if tag in ("main", "article") and self._main:
            self._main -= 1

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        elif not self._skipping:
            self._text.append(data)


def _decode(data: bytes) -> str:
    m = re.search(rb"charset=[\"']?([\w-]+)", data[:2048], re.I)
    for encoding in (m.group(1).decode() if m else "utf-8", "utf-8", "latin-1"):
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", errors="replace")


def _says_the_same(heading: str, title: str) -> bool:
    """"Leave rules" and "Leave rules | Acme", but not "Home" and "Home Improvement Guide"."""
    parts = [title, *re.split(r"\s+[|·•–—:-]+\s+", title)]
    return heading.lower() in [p.strip().lower() for p in parts]


def read_html(data: bytes) -> str:
    r = _Reader()
    r.feed(_decode(data))
    r.close()
    r._flush()
    main = [t for inside, t in r.blocks if inside]
    blocks = main if sum(map(len, main)) >= 200 else [t for _, t in r.blocks]
    title = " ".join(r.title.split())
    if title and not any(b.startswith("## ") and _says_the_same(b[3:], title) for b in blocks[:3]):
        blocks.insert(0, f"## {title}")
    out: list[str] = []
    for b in blocks:  # rows and list items stay together, everything else is a paragraph of its own
        joined = out and ((b.startswith("- ") and out[-1].split("\n")[-1].startswith("- ")) or (" | " in b and " | " in out[-1].split("\n")[-1]))
        if joined:
            out[-1] += "\n" + b
        elif not out or b != out[-1]:
            out.append(b)
    return "\n\n".join(out)
