"""Altair charts in the house style: quiet axes, no chart junk, status colours only where they carry meaning."""

from __future__ import annotations

import altair as alt
import pandas as pd

from frontend.ui import NAVY, OK, RISK, SLATE

_AXIS = {"labelColor": "#5B6B82", "titleColor": "#5B6B82", "gridColor": "#E6E9EE", "domainColor": "#DADFE6", "tickColor": "#DADFE6",
         "labelFont": "Inter", "titleFont": "Inter", "labelFontSize": 11, "titleFontSize": 11, "titleFontWeight": 500}


def _style(c: alt.Chart, height: int) -> alt.Chart:
    return (c.properties(height=height, background="transparent")
             .configure_view(strokeWidth=0).configure_axis(**_AXIS)
             .configure_legend(labelColor="#5B6B82", titleColor="#5B6B82", labelFont="Inter", titleFont="Inter", orient="top"))


def category_pass_rates(by_category: dict, threshold: float = 0.85) -> alt.Chart:
    df = pd.DataFrame([{"category": k.replace("_", " "), "pass rate": v["pass_rate"], "label": f'{v["passed"]}/{v["cases"]}'}
                       for k, v in by_category.items()])
    colour = alt.condition(alt.datum["pass rate"] >= threshold, alt.value(OK), alt.value("#B7802A"))
    base = alt.Chart(df).encode(y=alt.Y("category:N", title=None, sort=None))
    bars = base.mark_bar(height=16, cornerRadiusEnd=2).encode(
        x=alt.X("pass rate:Q", scale=alt.Scale(domain=[0, 1]), axis=alt.Axis(format="%", tickCount=5), title=None), color=colour,
        tooltip=["category", alt.Tooltip("pass rate:Q", format=".0%"), "label"])
    text = base.mark_text(align="left", dx=4, color="#5B6B82", fontSize=11).encode(x="pass rate:Q", text="label")
    rule = alt.Chart(pd.DataFrame({"t": [threshold]})).mark_rule(strokeDash=[3, 3], color=SLATE).encode(x="t:Q")
    return _style(bars + text + rule, 36 * max(1, len(df)) + 20)


def score_trend(iterations: list[dict], threshold: float = 0.85) -> alt.Chart:
    rows = []
    for it in iterations:
        label = f'iter {it["iteration"]} · v{it.get("agent_version", "?")}'
        rows += [{"pass": label, "metric": "score", "value": it["score"]}, {"pass": label, "metric": "pass rate", "value": it["pass_rate"]}]
    df = pd.DataFrame(rows)
    lo = max(0.0, min(df["value"].min(), threshold) - 0.1)  # zoom to the data: a +0.004 change must stay visible
    enc = {"x": alt.X("pass:N", title=None, sort=None, axis=alt.Axis(labelAngle=0)),
           "y": alt.Y("value:Q", scale=alt.Scale(domain=[lo, 1]), title=None, axis=alt.Axis(format=".0%", tickCount=5)),
           "color": alt.Color("metric:N", scale=alt.Scale(domain=["score", "pass rate"], range=[NAVY, "#B7802A"]), title=None)}
    line = alt.Chart(df).mark_line(strokeWidth=2).encode(**enc)
    pts = alt.Chart(df).mark_point(filled=True, size=60).encode(**enc, tooltip=["pass", "metric", alt.Tooltip("value:Q", format=".3f")])
    txt = {"fontSize": 11, "fontWeight": 600}
    above = alt.Chart(df[df.metric == "score"]).mark_text(dy=-12, **txt).encode(**enc, text=alt.Text("value:Q", format=".3f"))
    below = alt.Chart(df[df.metric == "pass rate"]).mark_text(dy=15, **txt).encode(**enc, text=alt.Text("value:Q", format=".0%"))
    rule = alt.Chart(pd.DataFrame({"t": [threshold]})).mark_rule(strokeDash=[3, 3], color=SLATE).encode(y="t:Q")
    return _style(line + pts + above + below + rule, 240)


def failure_mix(breakdown: dict) -> alt.Chart:
    df = pd.DataFrame([{"failure": k.replace("_", " "), "cases": v} for k, v in breakdown.items()])
    bars = alt.Chart(df).mark_bar(height=16, color=RISK, cornerRadiusEnd=2).encode(
        y=alt.Y("failure:N", title=None, sort="-x"), x=alt.X("cases:Q", title=None, axis=alt.Axis(tickMinStep=1, format="d")),
        tooltip=["failure", "cases"])
    return _style(bars, 36 * max(1, len(df)) + 20)


def risk_vs_outcome(rows: list[dict]) -> alt.Chart:
    """rows: case, risk, outcome ('failed' | 'passed'). Sorted by predicted risk: a good predictor stacks failures left."""
    df = pd.DataFrame(rows)
    order = list(df.sort_values("risk", ascending=False)["case"])
    bars = alt.Chart(df).mark_bar(width={"band": 0.72}).encode(
        x=alt.X("case:N", sort=order, title="cases, highest predicted risk first", axis=alt.Axis(labelAngle=-60, labelFontSize=9)),
        y=alt.Y("risk:Q", scale=alt.Scale(domain=[0, 1]), title="predicted risk", axis=alt.Axis(format=".1f", tickCount=5)),
        color=alt.Color("outcome:N", scale=alt.Scale(domain=["failed", "passed"], range=[RISK, "#AEB8C6"]), title="what actually happened"),
        tooltip=["case", alt.Tooltip("risk:Q", format=".2f"), "outcome", "predicted"])
    return _style(bars, 250)
