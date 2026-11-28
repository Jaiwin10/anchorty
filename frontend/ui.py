"""Shared UI primitives: one small design system for every page.

Colours come from the Streamlit theme (light and dark palettes in .streamlit/config.toml); the CSS below
only adds structure (spacing, rules, tiles, chips) using currentColor/transparent tints so it works in both.
"""

from __future__ import annotations

import html
import json
from datetime import UTC, datetime
from pathlib import Path

import streamlit as st

TONES = {
    "ok": ("#1F5C46", "rgba(31,92,70,0.12)"),
    "accent": ("#1F5C46", "rgba(31,92,70,0.10)"),
    "warn": ("#9A6A12", "rgba(183,134,42,0.16)"),
    "bad": ("#A33A28", "rgba(179,65,46,0.14)"),
    "neutral": ("inherit", "rgba(127,127,127,0.14)"),
}

# Brand mark: a line-drawn anchor (ring, stock, shank, arms with flukes). Drawn in currentColor so it follows the
# light and dark themes; the tinted tile behind it carries the brand green.
ANCHOR_MARK = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" '
    'stroke-linejoin="round" role="img" aria-label="Anchorty"><circle cx="12" cy="4.4" r="2.1"/><path d="M12 6.5V21"/>'
    '<path d="M8.2 10.2h7.6"/><path d="M4.6 13.6c0 4.1 3.3 7.4 7.4 7.4s7.4-3.3 7.4-7.4"/>'
    '<path d="M2.9 15.3l1.7-1.7 1.7 1.7"/><path d="M17.7 15.3l1.7-1.7 1.7 1.7"/></svg>'
)

CSS = """
<style>
:root { --anc-rule: rgba(127,127,127,0.22); --anc-muted: rgba(127,127,127,0.95); }
.block-container { padding-top: 2.2rem; padding-bottom: 4rem; max-width: 1280px; }
h1, h2, h3 { letter-spacing: -0.01em; }
.anc-eyebrow { font-size: 0.72rem; font-weight: 600; letter-spacing: 0.14em; text-transform: uppercase; color: var(--anc-muted); margin-bottom: 0.15rem; }
.anc-title { font-family: var(--st-heading-font, serif); font-size: 2.05rem; font-weight: 600; line-height: 1.15; margin: 0; }
.anc-sub { color: var(--anc-muted); font-size: 0.98rem; margin: 0.35rem 0 1.4rem 0; max-width: 60rem; }
.anc-rule { border: none; border-top: 1px solid var(--anc-rule); margin: 0.4rem 0 1.4rem 0; }
.anc-tile { border: 1px solid var(--anc-rule); border-radius: 0.6rem; padding: 0.95rem 1.05rem 0.85rem; height: 100%; }
.anc-tile .k { font-size: 0.74rem; letter-spacing: 0.06em; text-transform: uppercase; color: var(--anc-muted); font-weight: 600; }
.anc-tile .v { font-size: 1.75rem; font-weight: 600; line-height: 1.25; margin-top: 0.2rem; font-variant-numeric: tabular-nums; }
.anc-tile .s { font-size: 0.8rem; color: var(--anc-muted); margin-top: 0.15rem; }
.anc-chip { display: inline-block; padding: 0.12rem 0.55rem; border-radius: 999px; font-size: 0.74rem; font-weight: 600; letter-spacing: 0.02em; white-space: nowrap; }
.anc-card { border: 1px solid var(--anc-rule); border-radius: 0.6rem; padding: 1rem 1.1rem; margin-bottom: 0.75rem; }
.anc-card h4 { margin: 0 0 0.3rem 0; font-size: 1.02rem; }
.anc-muted { color: var(--anc-muted); font-size: 0.85rem; }
.anc-steps { display: flex; flex-wrap: wrap; gap: 0.35rem 0.5rem; margin: 0.3rem 0 1rem 0; }
.anc-step { font-size: 0.78rem; padding: 0.28rem 0.6rem; border-radius: 0.4rem; border: 1px solid var(--anc-rule); }
.anc-step.done { border-color: rgba(31,92,70,0.45); }
.anc-step.now { border-color: #1F5C46; background: rgba(31,92,70,0.12); font-weight: 600; }
.anc-step.err { border-color: #A33A28; background: rgba(179,65,46,0.12); }
.anc-mono { font-family: var(--st-code-font, monospace); font-size: 0.82rem; }
.anc-quote { border-left: 3px solid rgba(31,92,70,0.55); padding: 0.2rem 0 0.2rem 0.7rem; margin: 0.3rem 0; font-size: 0.88rem; }
[data-testid="stSidebarNav"] a span { font-size: 0.92rem; }
/* Brand first: Streamlit renders page navigation before sidebar content, so reorder header → brand → nav. */
[data-testid="stSidebarContent"] { display: flex; flex-direction: column; }
[data-testid="stSidebarHeader"] { order: -2; }
[data-testid="stSidebarUserContent"] { order: -1; padding-top: 0; padding-bottom: 0.2rem; }
.anc-brand { display: flex; align-items: center; gap: 0.7rem; padding: 0.1rem 0 0.9rem 0; margin-bottom: 0.4rem; border-bottom: 1px solid var(--anc-rule); }
.anc-mark { flex: none; width: 2.35rem; height: 2.35rem; border-radius: 0.55rem; display: grid; place-items: center;
            border: 1px solid var(--anc-rule); background: rgba(31,92,70,0.10); }
.anc-mark svg { width: 1.45rem; height: 1.45rem; }
.anc-word { font-family: var(--st-heading-font, serif); font-weight: 600; font-size: 1.3rem; letter-spacing: 0.16em; line-height: 1.05; }
.anc-word small { display: block; font-family: var(--st-font, sans-serif); font-size: 0.68rem; letter-spacing: 0.05em; font-weight: 500;
                  color: var(--anc-muted); margin-top: 0.22rem; }
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def header(title: str, subtitle: str = "", eyebrow: str = "") -> None:
    parts = []
    if eyebrow:
        parts.append(f'<div class="anc-eyebrow">{html.escape(eyebrow)}</div>')
    parts.append(f'<h1 class="anc-title">{html.escape(title)}</h1>')
    if subtitle:
        parts.append(f'<p class="anc-sub">{html.escape(subtitle)}</p>')
    st.markdown("".join(parts), unsafe_allow_html=True)


def rule() -> None:
    st.markdown('<hr class="anc-rule"/>', unsafe_allow_html=True)


def tile(label: str, value: str, sub: str = "") -> None:
    st.markdown(
        f'<div class="anc-tile"><div class="k">{html.escape(label)}</div><div class="v">{html.escape(value)}</div>'
        + (f'<div class="s">{html.escape(sub)}</div>' if sub else "")
        + "</div>",
        unsafe_allow_html=True,
    )


def chip_html(text: str, tone: str = "neutral") -> str:
    fg, bg = TONES.get(tone, TONES["neutral"])
    return f'<span class="anc-chip" style="color:{fg};background:{bg}">{html.escape(text)}</span>'


def chip(text: str, tone: str = "neutral") -> None:
    st.markdown(chip_html(text, tone), unsafe_allow_html=True)


READINESS_TONE = {"ready": "ok", "ready_with_caveats": "warn", "not_ready": "bad"}
STATUS_TONE = {"ready": "ok", "succeeded": "ok", "building": "accent", "running": "accent", "requirements": "neutral",
               "drafting": "neutral", "failed": "bad", "interrupted": "bad", "stopped_budget": "warn", "stopped_quota": "warn"}


def readiness_html(status: str | None) -> str:
    if not status:
        return chip_html("not evaluated", "neutral")
    return chip_html(status.replace("_", " "), READINESS_TONE.get(status, "neutral"))


def status_html(status: str | None) -> str:
    return chip_html((status or "unknown").replace("_", " "), STATUS_TONE.get(status or "", "neutral"))


def empty(title: str, body: str) -> None:
    st.markdown(f'<div class="anc-card"><h4>{html.escape(title)}</h4><div class="anc-muted">{html.escape(body)}</div></div>', unsafe_allow_html=True)


def score(x: float | None, digits: int = 2) -> str:
    return "—" if x is None else f"{x:.{digits}f}"


def pct(x: float | None) -> str:
    return "—" if x is None else f"{x:.0%}"


def ago(ts: str | None) -> str:
    if not ts:
        return "—"
    try:
        t = datetime.fromisoformat(ts)
    except ValueError:
        return ts
    secs = (datetime.now(UTC) - t).total_seconds()
    if secs < 60:
        return "just now"
    if secs < 3600:
        return f"{int(secs // 60)} min ago"
    if secs < 86400:
        return f"{int(secs // 3600)} h ago"
    return t.strftime("%d %b %Y")


def load_json(path: Path) -> dict | list | None:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def sidebar_brand() -> None:
    st.sidebar.markdown(
        f'<div class="anc-brand"><div class="anc-mark">{ANCHOR_MARK}</div>'
        '<div class="anc-word">ANCHORTY<small>Agents anchored in evidence</small></div></div>',
        unsafe_allow_html=True,
    )


def quote(text: str, source: str = "") -> None:
    src = f' <span class="anc-muted">— {html.escape(source)}</span>' if source else ""
    st.markdown(f'<div class="anc-quote">{html.escape(text)}{src}</div>', unsafe_allow_html=True)
