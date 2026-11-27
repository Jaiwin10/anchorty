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

CSS = """
<style>
:root { --vv-rule: rgba(127,127,127,0.22); --vv-muted: rgba(127,127,127,0.95); }
.block-container { padding-top: 2.2rem; padding-bottom: 4rem; max-width: 1280px; }
h1, h2, h3 { letter-spacing: -0.01em; }
.vv-eyebrow { font-size: 0.72rem; font-weight: 600; letter-spacing: 0.14em; text-transform: uppercase; color: var(--vv-muted); margin-bottom: 0.15rem; }
.vv-title { font-family: var(--st-heading-font, serif); font-size: 2.05rem; font-weight: 600; line-height: 1.15; margin: 0; }
.vv-sub { color: var(--vv-muted); font-size: 0.98rem; margin: 0.35rem 0 1.4rem 0; max-width: 60rem; }
.vv-rule { border: none; border-top: 1px solid var(--vv-rule); margin: 0.4rem 0 1.4rem 0; }
.vv-tile { border: 1px solid var(--vv-rule); border-radius: 0.6rem; padding: 0.95rem 1.05rem 0.85rem; height: 100%; }
.vv-tile .k { font-size: 0.74rem; letter-spacing: 0.06em; text-transform: uppercase; color: var(--vv-muted); font-weight: 600; }
.vv-tile .v { font-size: 1.75rem; font-weight: 600; line-height: 1.25; margin-top: 0.2rem; font-variant-numeric: tabular-nums; }
.vv-tile .s { font-size: 0.8rem; color: var(--vv-muted); margin-top: 0.15rem; }
.vv-chip { display: inline-block; padding: 0.12rem 0.55rem; border-radius: 999px; font-size: 0.74rem; font-weight: 600; letter-spacing: 0.02em; white-space: nowrap; }
.vv-card { border: 1px solid var(--vv-rule); border-radius: 0.6rem; padding: 1rem 1.1rem; margin-bottom: 0.75rem; }
.vv-card h4 { margin: 0 0 0.3rem 0; font-size: 1.02rem; }
.vv-muted { color: var(--vv-muted); font-size: 0.85rem; }
.vv-steps { display: flex; flex-wrap: wrap; gap: 0.35rem 0.5rem; margin: 0.3rem 0 1rem 0; }
.vv-step { font-size: 0.78rem; padding: 0.28rem 0.6rem; border-radius: 0.4rem; border: 1px solid var(--vv-rule); }
.vv-step.done { border-color: rgba(31,92,70,0.45); }
.vv-step.now { border-color: #1F5C46; background: rgba(31,92,70,0.12); font-weight: 600; }
.vv-step.err { border-color: #A33A28; background: rgba(179,65,46,0.12); }
.vv-mono { font-family: var(--st-code-font, monospace); font-size: 0.82rem; }
.vv-quote { border-left: 3px solid rgba(31,92,70,0.55); padding: 0.2rem 0 0.2rem 0.7rem; margin: 0.3rem 0; font-size: 0.88rem; }
[data-testid="stSidebarNav"] a span { font-size: 0.92rem; }
.vv-brand { font-family: var(--st-heading-font, serif); font-weight: 600; font-size: 1.35rem; letter-spacing: 0.08em; }
.vv-brand small { display: block; font-family: inherit; font-size: 0.7rem; letter-spacing: 0.04em; font-weight: 400; color: var(--vv-muted); }
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def header(title: str, subtitle: str = "", eyebrow: str = "") -> None:
    parts = []
    if eyebrow:
        parts.append(f'<div class="vv-eyebrow">{html.escape(eyebrow)}</div>')
    parts.append(f'<h1 class="vv-title">{html.escape(title)}</h1>')
    if subtitle:
        parts.append(f'<p class="vv-sub">{html.escape(subtitle)}</p>')
    st.markdown("".join(parts), unsafe_allow_html=True)


def rule() -> None:
    st.markdown('<hr class="vv-rule"/>', unsafe_allow_html=True)


def tile(label: str, value: str, sub: str = "") -> None:
    st.markdown(
        f'<div class="vv-tile"><div class="k">{html.escape(label)}</div><div class="v">{html.escape(value)}</div>'
        + (f'<div class="s">{html.escape(sub)}</div>' if sub else "")
        + "</div>",
        unsafe_allow_html=True,
    )


def chip_html(text: str, tone: str = "neutral") -> str:
    fg, bg = TONES.get(tone, TONES["neutral"])
    return f'<span class="vv-chip" style="color:{fg};background:{bg}">{html.escape(text)}</span>'


def chip(text: str, tone: str = "neutral") -> None:
    st.markdown(chip_html(text, tone), unsafe_allow_html=True)


READINESS_TONE = {"ready": "ok", "ready_with_caveats": "warn", "not_ready": "bad"}
STATUS_TONE = {"ready": "ok", "succeeded": "ok", "building": "accent", "running": "accent", "requirements": "neutral",
               "drafting": "neutral", "failed": "bad", "interrupted": "bad", "stopped_budget": "warn"}


def readiness_html(status: str | None) -> str:
    if not status:
        return chip_html("not evaluated", "neutral")
    return chip_html(status.replace("_", " "), READINESS_TONE.get(status, "neutral"))


def status_html(status: str | None) -> str:
    return chip_html((status or "unknown").replace("_", " "), STATUS_TONE.get(status or "", "neutral"))


def empty(title: str, body: str) -> None:
    st.markdown(f'<div class="vv-card"><h4>{html.escape(title)}</h4><div class="vv-muted">{html.escape(body)}</div></div>', unsafe_allow_html=True)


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
    st.sidebar.markdown('<div class="vv-brand">VALVERDE<small>Agent engineering platform</small></div>', unsafe_allow_html=True)


def quote(text: str, source: str = "") -> None:
    src = f' <span class="vv-muted">— {html.escape(source)}</span>' if source else ""
    st.markdown(f'<div class="vv-quote">{html.escape(text)}{src}</div>', unsafe_allow_html=True)
