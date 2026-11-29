"""Anchorty's interface kit: every page is built from these primitives, so spacing, type and colour stay consistent.

Design rules (kept short on purpose):
  * neutral workspace, navy chrome, one brass accent; status colours are reserved for status
  * figures live in one KPI strip per view, not a wall of cards
  * borders, not shadows; 6 px radii; monospace for identifiers and hashes
Colours for the Streamlit widgets come from .streamlit/config.toml; the CSS below only styles our own markup.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path

import streamlit as st

NAVY, BRASS, OK, RISK, SLATE = "#1B3A6B", "#B7802A", "#2E7D5B", "#B42318", "#5B6B82"
TONES = {  # foreground, tint
    "ok": (OK, "rgba(46,125,91,0.10)"),
    "warn": ("#8A5F17", "rgba(183,128,42,0.14)"),
    "bad": (RISK, "rgba(180,35,24,0.09)"),
    "info": (NAVY, "rgba(27,58,107,0.08)"),
    "accent": (NAVY, "rgba(27,58,107,0.08)"),
    "neutral": ("#475467", "rgba(91,107,130,0.10)"),
}

ANCHOR_MARK = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" '
    'stroke-linejoin="round" role="img" aria-label="Anchorty"><circle cx="12" cy="4.4" r="2.1"/><path d="M12 6.5V21"/>'
    '<path d="M8.2 10.2h7.6"/><path d="M4.6 13.6c0 4.1 3.3 7.4 7.4 7.4s7.4-3.3 7.4-7.4"/>'
    '<path d="M2.9 15.3l1.7-1.7 1.7 1.7"/><path d="M17.7 15.3l1.7-1.7 1.7 1.7"/></svg>'
)

CSS = """
<style>
:root { --a-line:#DADFE6; --a-line-soft:#E6E9EE; --a-muted:#5B6B82; --a-ink:#101828; --a-navy:#1B3A6B; --a-brass:#B7802A;
        --a-surface:#FFFFFF; --a-mono: var(--st-code-font, "JetBrains Mono", monospace); }
.block-container { padding-top: 1.6rem; padding-bottom: 4rem; max-width: 1320px; }
h1, h2, h3, h4 { letter-spacing: -0.012em; }
/* ---------- page header ---------- */
.a-crumb { font-size: .74rem; font-weight: 600; letter-spacing: .08em; text-transform: uppercase; color: var(--a-muted); margin-bottom: .3rem; }
.a-crumb b { color: var(--a-brass); font-weight: 600; }
.a-title { font-size: 1.75rem; font-weight: 650; line-height: 1.2; margin: 0; color: var(--a-ink); }
.a-desc { color: var(--a-muted); font-size: .95rem; line-height: 1.5; margin: .4rem 0 1.25rem 0; max-width: 62rem; }
/* ---------- section heading ---------- */
.a-section { display:flex; align-items:baseline; justify-content:space-between; gap:1rem; border-bottom:1px solid var(--a-line);
             padding-bottom:.4rem; margin:1.5rem 0 .8rem 0; }
.a-section h3 { font-size:.98rem; font-weight:600; margin:0; padding:0; color:var(--a-ink); }
.a-section span { font-size:.8rem; color:var(--a-muted); text-align:right; }
/* ---------- KPI strip ---------- */
.a-kpis { display:grid; grid-auto-flow:column; grid-auto-columns:minmax(0,1fr); border:1px solid var(--a-line); border-radius:6px;
          background:var(--a-surface); margin:.2rem 0 1rem 0; }
.a-kpi { padding:.8rem 1rem .75rem; border-left:1px solid var(--a-line-soft); min-width:0; }
.a-kpi:first-child { border-left:none; }
.a-kpi .k { font-size:.72rem; letter-spacing:.06em; text-transform:uppercase; color:var(--a-muted); font-weight:600; white-space:nowrap;
            overflow:hidden; text-overflow:ellipsis; }
.a-kpi .v { font-size:1.45rem; font-weight:650; line-height:1.25; margin-top:.25rem; font-variant-numeric:tabular-nums; color:var(--a-ink);
            white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.a-kpi .v.ok { color:#2E7D5B; } .a-kpi .v.warn { color:#8A5F17; } .a-kpi .v.bad { color:#B42318; }
.a-kpi .n { font-size:.78rem; color:var(--a-muted); margin-top:.15rem; line-height:1.35; }
@media (max-width: 1100px) { .a-kpis { grid-auto-flow:row; grid-template-columns:repeat(3,minmax(0,1fr)); }
  .a-kpi:nth-child(3n+1) { border-left:none; } .a-kpi { border-top:1px solid var(--a-line-soft); } }
/* ---------- badges ---------- */
.a-badge { display:inline-block; padding:.1rem .45rem; border-radius:4px; font-size:.72rem; font-weight:600; letter-spacing:.02em;
           white-space:nowrap; vertical-align:middle; line-height:1.5; }
.a-dot { display:inline-block; width:.5rem; height:.5rem; border-radius:50%; margin-right:.4rem; vertical-align:middle; }
/* ---------- panels, callouts, quotes ---------- */
.a-panel { border:1px solid var(--a-line); border-radius:6px; background:var(--a-surface); padding:.9rem 1rem; margin-bottom:.75rem; }
.a-panel h4 { margin:0 0 .25rem 0; font-size:.98rem; font-weight:600; }
.a-panel p { margin:.2rem 0; }
.a-muted { color:var(--a-muted); font-size:.84rem; }
.a-mono { font-family:var(--a-mono); font-size:.8rem; }
.a-callout { border:1px solid var(--a-line); border-left:3px solid var(--a-navy); border-radius:6px; background:var(--a-surface);
             padding:.7rem .9rem; margin:.4rem 0 1rem 0; font-size:.9rem; line-height:1.5; }
.a-callout.warn { border-left-color:var(--a-brass); } .a-callout.bad { border-left-color:#B42318; } .a-callout.ok { border-left-color:#2E7D5B; }
.a-callout b.t { display:block; margin-bottom:.15rem; }
.a-quote { border-left:2px solid var(--a-brass); padding:.15rem 0 .15rem .7rem; margin:.35rem 0; font-size:.86rem; line-height:1.45; }
.a-quote .src { display:block; font-family:var(--a-mono); font-size:.72rem; color:var(--a-muted); margin-top:.15rem; }
.a-empty { border:1px dashed #C9CFD8; border-radius:6px; padding:1.4rem 1.2rem; background:transparent; margin:.4rem 0 1rem 0; }
.a-empty h4 { margin:0 0 .2rem 0; font-size:.95rem; font-weight:600; }
/* ---------- stepper ---------- */
.a-steps { display:flex; flex-wrap:wrap; margin:.2rem 0 1.1rem 0; border:1px solid var(--a-line); border-radius:6px; overflow:hidden;
           background:var(--a-surface); }
.a-step { flex:1 1 0; min-width:8.5rem; padding:.5rem .7rem; font-size:.78rem; color:var(--a-muted); border-left:1px solid var(--a-line-soft);
          display:flex; align-items:center; gap:.45rem; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.a-step:first-child { border-left:none; }
.a-step i { font-style:normal; font-family:var(--a-mono); font-size:.7rem; width:1.15rem; height:1.15rem; border-radius:50%; display:inline-grid;
            place-items:center; border:1px solid #C9CFD8; flex:none; }
.a-step.done { color:var(--a-ink); } .a-step.done i { background:#2E7D5B; border-color:#2E7D5B; color:#fff; }
.a-step.now { color:var(--a-ink); font-weight:600; background:rgba(27,58,107,.06); } .a-step.now i { border-color:var(--a-navy); color:var(--a-navy); }
.a-step.err { color:#B42318; font-weight:600; } .a-step.err i { border-color:#B42318; }
.a-step.skip { opacity:.55; }
/* ---------- inline score bar ---------- */
.a-bar { display:inline-block; width:4.5rem; height:.4rem; background:#E6E9EE; border-radius:3px; vertical-align:middle; margin-right:.45rem; overflow:hidden; }
.a-bar > span { display:block; height:100%; }
/* ---------- agent banner ---------- */
.a-agent { display:flex; align-items:center; justify-content:space-between; gap:1rem; border:1px solid var(--a-line); border-radius:6px;
           background:var(--a-surface); padding:.75rem 1rem; margin:.1rem 0 1rem 0; }
.a-agent .nm { font-weight:600; font-size:1.02rem; } .a-agent .id { font-family:var(--a-mono); font-size:.74rem; color:var(--a-muted); margin-top:.15rem; }
.a-agent .rt { text-align:right; font-size:.8rem; color:var(--a-muted); white-space:nowrap; line-height:1.35; }
.a-agent .rt b { font-size:1.3rem; color:var(--a-ink); font-variant-numeric:tabular-nums; }
/* ---------- process cards ---------- */
.a-flow { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:.6rem; margin:.3rem 0 1rem 0; }
.a-flow .f { border:1px solid var(--a-line); border-radius:6px; background:var(--a-surface); padding:.7rem .8rem; }
.a-flow .f .h { font-size:.7rem; font-family:var(--a-mono); color:var(--a-brass); font-weight:500; }
.a-flow .f .t { font-weight:600; font-size:.9rem; margin:.15rem 0 .2rem; }
.a-flow .f .d { font-size:.8rem; color:var(--a-muted); line-height:1.4; }
@media (max-width: 1100px) { .a-flow { grid-template-columns:repeat(2,minmax(0,1fr)); } }
/* ---------- compact markdown tables ---------- */
.a-table { width:100%; border-collapse:separate; border-spacing:0; font-size:.86rem; background:var(--a-surface); border:1px solid var(--a-line);
           border-radius:6px; margin-bottom:.8rem; }
.a-table th { text-align:left; font-size:.7rem; letter-spacing:.05em; text-transform:uppercase; color:var(--a-muted); font-weight:600;
              background:#EEF0F4; padding:.45rem .7rem; border-bottom:1px solid var(--a-line); }
.a-table th:first-child { border-top-left-radius:6px; } .a-table th:last-child { border-top-right-radius:6px; }
.a-table td { padding:.5rem .7rem; border-bottom:1px solid var(--a-line-soft); vertical-align:top; }
.a-table td + td { overflow-wrap:break-word; }
.a-table tr:last-child td { border-bottom:none; }
.a-table td.num { font-variant-numeric:tabular-nums; white-space:nowrap; }
/* ---------- sidebar ---------- */
[data-testid="stSidebarContent"] { display:flex; flex-direction:column; }
[data-testid="stSidebarHeader"] { order:-2; }
[data-testid="stSidebarUserContent"] { order:-1; padding-top:0; padding-bottom:.2rem; }
[data-testid="stSidebarNav"] a span { font-size:.9rem; }
[data-testid="stNavSectionHeader"] { font-size:.68rem !important; letter-spacing:.12em; text-transform:uppercase; }
.a-brand { display:flex; align-items:center; gap:.65rem; padding:.1rem 0 .9rem 0; margin-bottom:.3rem; border-bottom:1px solid #22324A; }
.a-mark { flex:none; width:2.15rem; height:2.15rem; border-radius:6px; display:grid; place-items:center; color:#E0A84F;
          border:1px solid #2A3B55; background:#13223A; }
.a-mark svg { width:1.3rem; height:1.3rem; }
.a-word { font-weight:700; font-size:1.02rem; letter-spacing:.2em; color:#EEF2F7; line-height:1.1; }
.a-word small { display:block; font-size:.68rem; letter-spacing:.02em; font-weight:500; color:#8C9AAF; margin-top:.2rem; }
.a-side-k { font-size:.66rem; letter-spacing:.12em; text-transform:uppercase; color:#7F8EA3; margin:.2rem 0 .25rem; font-weight:600; }
.a-side-agent { font-size:.8rem; color:#AEB9C8; line-height:1.45; margin-top:.35rem; }
.a-side-agent b { color:#EEF2F7; font-weight:600; }
/* ---------- streamlit refinements ---------- */
[data-testid="stTabs"] [data-baseweb="tab-list"] { gap:1.2rem; }
[data-testid="stMetricValue"] { font-variant-numeric:tabular-nums; }
[data-testid="stMarkdownContainer"] code { color:#1B3A6B; background:#ECEEF2; }
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def _e(x: object) -> str:
    return html.escape(str(x))


def _wbr(x: object) -> str:
    """Escape, then allow line breaks after _ . / so file names and ids wrap without breaking ordinary words."""
    return re.sub(r"([_./])", r"\1<wbr>", _e(x))


# ----------------------------------------------------------------------------------------------- structure
def page_header(title: str, description: str = "", crumb: str = "") -> None:
    parts = []
    if crumb:
        head, _, tail = crumb.partition("/")
        parts.append(f'<div class="a-crumb">{_e(head.strip())}' + (f" / <b>{_e(tail.strip())}</b>" if tail else "") + "</div>")
    parts.append(f'<h1 class="a-title">{_e(title)}</h1>')
    if description:
        parts.append(f'<p class="a-desc">{_e(description)}</p>')
    st.markdown("".join(parts), unsafe_allow_html=True)


header = page_header  # backwards-compatible name


def section(title: str, note: str = "") -> None:
    st.markdown(f'<div class="a-section"><h3>{_e(title)}</h3>{f"<span>{_e(note)}</span>" if note else ""}</div>', unsafe_allow_html=True)


def kpis(items: Sequence[tuple]) -> None:
    """One bordered strip of figures. Each item: (label, value[, note[, tone]]), tone in ok/warn/bad."""
    cells = []
    for it in items:
        label, value, note, tone = (list(it) + ["", ""])[:4]
        cells.append(f'<div class="a-kpi"><div class="k">{_e(label)}</div><div class="v {tone}">{_e(value)}</div>'
                     + (f'<div class="n">{_e(note)}</div>' if note else "") + "</div>")
    st.markdown(f'<div class="a-kpis">{"".join(cells)}</div>', unsafe_allow_html=True)


def tile(label: str, value: str, sub: str = "") -> None:  # single-figure variant for narrow columns
    kpis([(label, value, sub)])


def badge_html(text: str, tone: str = "neutral") -> str:
    fg, bg = TONES.get(tone, TONES["neutral"])
    return f'<span class="a-badge" style="color:{fg};background:{bg}">{_e(text)}</span>'


chip_html = badge_html  # backwards-compatible name


def badge(text: str, tone: str = "neutral") -> None:
    st.markdown(badge_html(text, tone), unsafe_allow_html=True)


chip = badge


def dot_html(tone: str) -> str:
    return f'<span class="a-dot" style="background:{TONES.get(tone, TONES["neutral"])[0]}"></span>'


def callout(body: str, tone: str = "info", title: str = "") -> None:
    st.markdown(f'<div class="a-callout {tone}">{f"<b class=t>{_e(title)}</b>" if title else ""}{_e(body)}</div>', unsafe_allow_html=True)


def empty(title: str, body: str) -> None:
    st.markdown(f'<div class="a-empty"><h4>{_e(title)}</h4><div class="a-muted">{_e(body)}</div></div>', unsafe_allow_html=True)


def quote(text: str, source: str = "") -> None:
    st.markdown(f'<div class="a-quote">{_e(text)}{f"<span class=src>{_e(source)}</span>" if source else ""}</div>', unsafe_allow_html=True)


def rule() -> None:
    st.markdown('<div style="border-top:1px solid #DADFE6;margin:1rem 0"></div>', unsafe_allow_html=True)


def stepper(steps: Iterable[tuple[str, str]]) -> None:
    """steps: (label, state) with state in done / now / err / skip / todo."""
    cells = "".join(
        f'<div class="a-step {state}" title="{_e(label)}"><i>{"✓" if state == "done" else ("!" if state == "err" else i + 1)}</i>{_e(label)}</div>'
        for i, (label, state) in enumerate(steps)
    )
    st.markdown(f'<div class="a-steps">{cells}</div>', unsafe_allow_html=True)


def flow(cards: Sequence[tuple[str, str, str]]) -> None:
    """Numbered process cards: (tag, title, description)."""
    st.markdown('<div class="a-flow">' + "".join(
        f'<div class="f"><div class="h">{_e(h)}</div><div class="t">{_e(t)}</div><div class="d">{_e(d)}</div></div>' for h, t, d in cards
    ) + "</div>", unsafe_allow_html=True)


def table(rows: Sequence[dict], numeric: Iterable[str] = (), html_cols: Iterable[str] = ()) -> None:
    """Compact read-only table for short lists where a dataframe widget is overkill. html_cols hold trusted markup."""
    if not rows:
        return
    cols, num, raw = list(rows[0]), set(numeric), set(html_cols)
    head = "".join(f"<th>{_e(c)}</th>" for c in cols)
    body = "".join(
        "<tr>" + "".join(f'<td class="{"num" if c in num else ""}">{r[c] if c in raw else _wbr(r[c])}</td>' for c in cols) + "</tr>" for r in rows
    )
    st.markdown(f'<table class="a-table"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>', unsafe_allow_html=True)


# ----------------------------------------------------------------------------------------------- status
READINESS_TONE = {"ready": "ok", "ready_with_caveats": "warn", "not_ready": "bad"}
STATUS_TONE = {"ready": "ok", "succeeded": "ok", "building": "info", "running": "info", "requirements": "neutral", "drafting": "neutral",
               "failed": "bad", "interrupted": "bad", "cancelled": "neutral", "stopped_budget": "warn", "stopped_quota": "warn"}


def readiness_html(status: str | None) -> str:
    if not status:
        return badge_html("not evaluated", "neutral")
    return badge_html(status.replace("_", " "), READINESS_TONE.get(status, "neutral"))


def status_html(status: str | None) -> str:
    return badge_html((status or "unknown").replace("_", " "), STATUS_TONE.get(status or "", "neutral"))


def score_tone(x: float | None, threshold: float = 0.85) -> str:
    if x is None:
        return ""
    return "ok" if x >= threshold else ("warn" if x >= 0.7 else "bad")


def bar_html(x: float | None, threshold: float = 0.85) -> str:
    if x is None:
        return '<span class="a-muted">—</span>'
    colour = TONES[score_tone(x, threshold) or "neutral"][0]
    return f'<span class="a-bar"><span style="width:{max(0.0, min(1.0, x)) * 100:.0f}%;background:{colour}"></span></span>{x:.2f}'


def agent_banner(agent: dict, scorecard: dict | None = None) -> None:
    sc = scorecard or {}
    score_txt = ""
    if agent.get("final_score") is not None:
        cases = sc.get("eval_cases")
        score_txt = (f'<div class="rt">final score<br/><b>{agent["final_score"]:.2f}</b>'
                     + (f'<br/>{sc.get("final_pass_rate", 0):.0%} of {cases} cases pass' if cases else "") + "</div>")
    origin = {"demo": "stored demonstration run", "imported": "imported bundle"}.get(agent.get("origin") or "", "built in this workspace")
    # a finished build's status ("ready") would contradict a "not ready" verdict; show build status only while it matters
    status = "" if agent.get("status") in ("ready", "succeeded") and agent.get("readiness") else status_html(agent.get("status"))
    st.markdown(
        f'<div class="a-agent"><div><div class="nm">{_e(agent["name"])} &nbsp;{status} {readiness_html(agent.get("readiness"))}</div>'
        f'<div class="id">{_e(agent["id"])} · v{agent.get("current_version") or 0} · {origin}</div></div>{score_txt}</div>',
        unsafe_allow_html=True,
    )


# ----------------------------------------------------------------------------------------------- formatting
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
        f'<div class="a-brand"><div class="a-mark">{ANCHOR_MARK}</div>'
        '<div class="a-word">ANCHORTY<small>Agents anchored in evidence</small></div></div>',
        unsafe_allow_html=True,
    )
