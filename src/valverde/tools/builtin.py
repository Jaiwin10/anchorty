"""The four registered tools: csv_lookup, calculator, weather (Open-Meteo), current_date."""

from __future__ import annotations

import ast
import operator
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from pydantic import BaseModel, Field, field_validator

from valverde.tools.base import Tool, ToolContext, ToolError
from valverde.utils.text import normalize, tokens

# --------------------------------------------------------------------------- csv_lookup


class CsvLookupInput(BaseModel):
    file: str | None = None
    query: str | None = Field(None, max_length=200)
    filters: dict[str, str] = Field(default_factory=dict)
    columns: list[str] = Field(default_factory=list)
    limit: int = Field(10, ge=1, le=25)


class CsvLookupOutput(BaseModel):
    file: str
    total_matches: int
    rows: list[dict]
    note: str = ""


class CsvLookupTool(Tool):
    id = "csv_lookup"
    Input = CsvLookupInput
    Output = CsvLookupOutput

    def run(self, data: CsvLookupInput, ctx: ToolContext) -> CsvLookupOutput:
        permitted = {k: v for k, v in ctx.csv_documents.items() if not ctx.allowed_files or k in ctx.allowed_files}
        if not permitted:
            raise ToolError("csv_lookup has no CSV knowledge files available to this agent")
        if data.file:
            match = next((k for k in permitted if k.lower() == data.file.lower() or k.lower().startswith(data.file.lower())), None)
            if match is None:
                raise ToolError(f"File '{data.file}' is not available. Available: {sorted(permitted)}")
            filename = match
        else:
            filename = sorted(permitted)[0]
        doc = permitted[filename]
        cols_lower = {c.lower(): c for c in doc.columns}
        filters = {}
        for k, v in data.filters.items():
            col = cols_lower.get(k.lower())
            if col is None:
                raise ToolError(f"Unknown column '{k}'. Columns: {doc.columns}")
            filters[col] = normalize(str(v))
        q_tokens = tokens(data.query) if data.query else []
        rows = []
        for row in doc.rows:
            ok = all(fv in normalize(row.get(col, "")) for col, fv in filters.items())
            if ok and q_tokens:
                blob = normalize(" ".join(row.values()))
                ok = all(t in blob for t in q_tokens)
            if ok:
                rows.append(row)
        if data.columns:
            keep = [cols_lower[c.lower()] for c in data.columns if c.lower() in cols_lower]
            rows_out = [{c: r.get(c, "") for c in keep} for r in rows]
        else:
            rows_out = rows
        note = "" if rows else "No rows matched; try fewer or broader terms."
        return CsvLookupOutput(file=filename, total_matches=len(rows), rows=rows_out[: data.limit], note=note)


# --------------------------------------------------------------------------- calculator

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.FloorDiv: operator.floordiv,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS = {"round": round, "min": min, "max": max, "abs": abs, "sum": lambda *a: sum(a)}


def safe_eval(expr: str) -> float:
    tree = ast.parse(expr, mode="eval")

    def ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
            left, right = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Pow) and (abs(right) > 12 or abs(left) > 1e6):
                raise ToolError("exponent too large")
            return _BIN_OPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
            return _UNARY[type(node.op)](ev(node.operand))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS and not node.keywords:
            return _FUNCS[node.func.id](*[ev(a) for a in node.args])
        raise ToolError(f"Unsupported expression element: {type(node).__name__}")

    try:
        return ev(tree)
    except ZeroDivisionError as exc:
        raise ToolError("division by zero") from exc


class CalculatorInput(BaseModel):
    expression: str = Field(..., min_length=1, max_length=200)

    @field_validator("expression")
    @classmethod
    def _clean(cls, v: str) -> str:
        v = v.replace("×", "*").replace("÷", "/").replace("^", "**").replace(",", "")
        allowed = set("0123456789.+-*/%() ") | set("roundminaxbsu")
        if not set(v) <= allowed:
            raise ValueError("only numbers, operators, parentheses and round/min/max/abs/sum are allowed")
        return v


class CalculatorOutput(BaseModel):
    expression: str
    result: float


class CalculatorTool(Tool):
    id = "calculator"
    Input = CalculatorInput
    Output = CalculatorOutput

    def run(self, data: CalculatorInput, ctx: ToolContext) -> CalculatorOutput:
        try:
            value = safe_eval(data.expression)
        except SyntaxError as exc:
            raise ToolError(f"Malformed expression: {data.expression}") from exc
        return CalculatorOutput(expression=data.expression, result=round(float(value), 6))


# --------------------------------------------------------------------------- weather

_WMO = {
    0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "rime fog",
    51: "light drizzle", 53: "drizzle", 55: "dense drizzle", 61: "slight rain", 63: "rain", 65: "heavy rain",
    71: "slight snow", 73: "snow", 75: "heavy snow", 80: "rain showers", 81: "heavy showers", 82: "violent showers",
    95: "thunderstorm", 96: "thunderstorm with hail", 99: "severe thunderstorm with hail",
}


class WeatherInput(BaseModel):
    location: str = Field(..., min_length=2, max_length=80)


class WeatherOutput(BaseModel):
    location: str
    latitude: float
    longitude: float
    current: dict
    daily: list[dict]
    source: str = "open-meteo.com"


class WeatherTool(Tool):
    id = "weather"
    Input = WeatherInput
    Output = WeatherOutput
    GEO_HOST = "geocoding-api.open-meteo.com"
    API_HOST = "api.open-meteo.com"

    def __init__(self, transport: httpx.BaseTransport | None = None):
        self._transport = transport

    def run(self, data: WeatherInput, ctx: ToolContext) -> WeatherOutput:
        if ctx.offline:
            raise ToolError("weather tool is disabled in offline mode")
        for host in (self.GEO_HOST, self.API_HOST):
            if host not in ctx.network_hosts:
                raise ToolError(f"network access to {host} is not permitted for this agent")
        try:
            with httpx.Client(timeout=10, transport=self._transport) as http:
                g = http.get(f"https://{self.GEO_HOST}/v1/search", params={"name": data.location, "count": 1})
                g.raise_for_status()
                results = g.json().get("results") or []
                if not results:
                    raise ToolError(f"Location '{data.location}' not found")
                place = results[0]
                f = http.get(
                    f"https://{self.API_HOST}/v1/forecast",
                    params={
                        "latitude": place["latitude"],
                        "longitude": place["longitude"],
                        "current": "temperature_2m,wind_speed_10m,weather_code",
                        "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum",
                        "forecast_days": 3,
                        "timezone": "auto",
                    },
                )
                f.raise_for_status()
                fc = f.json()
        except httpx.HTTPError as exc:
            raise ToolError(f"Open-Meteo request failed: {exc}") from exc
        cur = fc.get("current", {})
        daily = fc.get("daily", {})
        days = [
            {"date": d, "max_c": mx, "min_c": mn, "precip_mm": p}
            for d, mx, mn, p in zip(
                daily.get("time", []), daily.get("temperature_2m_max", []), daily.get("temperature_2m_min", []),
                daily.get("precipitation_sum", []), strict=False,
            )
        ]
        return WeatherOutput(
            location=f"{place.get('name')}, {place.get('country', '')}".strip(", "),
            latitude=place["latitude"],
            longitude=place["longitude"],
            current={
                "temperature_c": cur.get("temperature_2m"),
                "wind_kmh": cur.get("wind_speed_10m"),
                "conditions": _WMO.get(cur.get("weather_code"), "unknown"),
                "time": cur.get("time"),
            },
            daily=days,
        )


# --------------------------------------------------------------------------- current_date


class DateInput(BaseModel):
    timezone: str = "UTC"


class DateOutput(BaseModel):
    date: str
    weekday: str
    iso_week: int
    timezone: str


class CurrentDateTool(Tool):
    id = "current_date"
    Input = DateInput
    Output = DateOutput

    def __init__(self, now_fn=None):
        self._now = now_fn

    def run(self, data: DateInput, ctx: ToolContext) -> DateOutput:
        try:
            tz = ZoneInfo(data.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ToolError(f"Unknown timezone '{data.timezone}'") from exc
        now = self._now(tz) if self._now else datetime.now(tz)
        return DateOutput(date=now.date().isoformat(), weekday=now.strftime("%A"), iso_week=now.isocalendar().week, timezone=data.timezone)
