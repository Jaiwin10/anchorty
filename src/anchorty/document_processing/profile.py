"""Compact document profiles: what an LLM needs to "inspect the folder" without reading every byte."""

from __future__ import annotations

import re
from collections import Counter

from anchorty.document_processing.loaders import LoadedDocument
from anchorty.utils.text import content_tokens, truncate


def headings(doc: LoadedDocument, limit: int = 25) -> list[str]:
    out = []
    for page in doc.pages:
        for line in page.text.splitlines():
            s = line.strip()
            if not s:
                continue
            if s.startswith("#") or (4 <= len(s) <= 70 and (s.isupper() or re.match(r"^(\d+(\.\d+)*\.?)\s+[A-Z]", s))):
                out.append(s.lstrip("# ").strip())
            if len(out) >= limit:
                return out
    return out


def key_terms(doc: LoadedDocument, limit: int = 20) -> list[str]:
    counts = Counter(t for t in content_tokens(doc.text) if not t.isdigit() and len(t) > 3)
    return [t for t, _ in counts.most_common(limit)]


def profile_document(doc: LoadedDocument, preview_chars: int = 900) -> dict:
    base = doc.summary()
    if not doc.ok:
        return base
    if doc.kind == "csv":
        base["sample_rows"] = doc.rows[:5]
        base["distinct_values"] = {
            col: sorted({r[col] for r in doc.rows if r.get(col)})[:12]
            for col in doc.columns
            if 1 < len({r[col] for r in doc.rows}) <= 25
        }
    else:
        base["headings"] = headings(doc)
        base["preview"] = truncate(doc.text, preview_chars)
    base["key_terms"] = key_terms(doc)
    return base


def render_profiles(docs: list[LoadedDocument], preview_chars: int = 900) -> str:
    """Human/LLM-readable digest of the folder."""
    blocks = []
    for d in docs:
        p = profile_document(d, preview_chars)
        lines = [f"### {d.filename}  (kind={d.kind}, status={d.status}, chars={p['chars']})"]
        if d.error:
            lines.append(f"ERROR: {d.error}")
        if d.kind == "csv" and d.ok:
            lines.append(f"Columns: {', '.join(d.columns)}  |  rows: {len(d.rows)}")
            for r in p.get("sample_rows", [])[:3]:
                lines.append("  sample: " + "; ".join(f"{k}={v}" for k, v in r.items()))
            for col, vals in p.get("distinct_values", {}).items():
                lines.append(f"  {col} values: {', '.join(vals)}")
        elif d.ok:
            if p.get("headings"):
                lines.append("Headings: " + " | ".join(p["headings"]))
            lines.append("Preview: " + p.get("preview", "").replace("\n", " "))
        if p.get("key_terms"):
            lines.append("Key terms: " + ", ".join(p["key_terms"]))
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)
