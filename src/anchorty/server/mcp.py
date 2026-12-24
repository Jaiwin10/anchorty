"""Agents as tools for other AI apps, over the Model Context Protocol (streamable HTTP, without sessions).

An app that is given the address and an agent key sees one tool, "ask", described with what this agent knows. Keys, limits
and answers are the same as for `POST /api/v1/ask`.
"""

from __future__ import annotations

import json
from collections.abc import Callable

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from anchorty import __version__
from anchorty.pipeline.factory import load_artifact
from anchorty.server.chat import MAX_MESSAGE_CHARS
from anchorty.server.errors import ApiError
from anchorty.server.releases import serving
from anchorty.server.service import Service

VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
_PARSE, _INVALID, _NO_METHOD, _BAD_PARAMS = -32700, -32600, -32601, -32602


def _error(id_: object, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}


def tool(service: Service, agent: dict) -> dict:
    d = load_artifact(serving(service, agent), "agent_definition.json") or {}
    topics = ", ".join(d.get("supported_topics", [])[:12])
    return {
        "name": "ask", "title": f"Ask {d.get('name', 'the agent')}",
        "description": f"{d.get('purpose', '')} Answers only from its own documents, with quotes, and says so when they do not cover something."
                       + (f" It knows about: {topics}." if topics else ""),
        "inputSchema": {"type": "object", "required": ["question"], "additionalProperties": False, "properties": {
            "question": {"type": "string", "maxLength": MAX_MESSAGE_CHARS, "description": "One question, in full sentences"},
            "chat_id": {"type": "string", "description": "From an earlier answer, to ask a follow-up"}}},
        "outputSchema": {"type": "object", "required": ["answer", "declined", "citations", "chat_id"], "properties": {
            "answer": {"type": "string"}, "declined": {"type": "boolean"}, "chat_id": {"type": "string"},
            "citations": {"type": "array", "items": {"type": "object", "properties": {"source": {"type": ["string", "null"]}, "quote": {"type": "string"}, "url": {"type": ["string", "null"]}}}}}},
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    }


def _call(params: dict, ask: Callable[[str, str | None], dict]) -> dict:
    args = params.get("arguments") or {}
    question, chat_id = args.get("question"), args.get("chat_id")
    if not isinstance(question, str) or not 0 < len(question.strip()) <= MAX_MESSAGE_CHARS or not isinstance(chat_id, str | None):
        return {"isError": True, "content": [{"type": "text", "text": f"`question` must be a text of up to {MAX_MESSAGE_CHARS} characters."}]}
    try:
        got = ask(question.strip(), chat_id)
    except ApiError as exc:  # the calling model can read this and decide what to do
        return {"isError": True, "content": [{"type": "text", "text": exc.message}]}
    m = got["message"]
    out = {"answer": m["text"], "declined": m["declined"], "citations": m["citations"], "chat_id": got["chat_id"]}
    quotes = "".join(f"\n- {c['source']}: \"{c['quote']}\"" for c in m["citations"])
    return {"content": [{"type": "text", "text": m["text"] + (f"\n\nSources:{quotes}" if quotes else "")}], "structuredContent": out, "isError": False}


def answer(service: Service, agent: dict, message: object, ask: Callable[[str, str | None], dict]) -> dict | None:
    """The reply to one JSON-RPC message; None if it does not want one."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        return _error(message.get("id") if isinstance(message, dict) else None, _INVALID, "Not a JSON-RPC 2.0 request")
    method, params, id_ = message["method"], message.get("params") or {}, message.get("id")
    if "id" not in message:
        return None  # a notification
    if not isinstance(params, dict):
        return _error(id_, _BAD_PARAMS, "params must be an object")
    if method == "initialize":
        wanted = params.get("protocolVersion")
        return {"jsonrpc": "2.0", "id": id_, "result": {
            "protocolVersion": wanted if wanted in VERSIONS else VERSIONS[0], "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "anchorty", "title": agent["name"], "version": __version__},
            "instructions": "Use `ask` for questions about this agent's documents. Pass on its quotes, and say so when it declines."}}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": id_, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": id_, "result": {"tools": [tool(service, agent)]}}
    if method == "tools/call":
        if params.get("name") != "ask":
            return _error(id_, _BAD_PARAMS, f"There is no tool called {params.get('name')!r}")
        return {"jsonrpc": "2.0", "id": id_, "result": _call(params, ask)}
    return _error(id_, _NO_METHOD, f"{method} is not supported")


async def read(request: Request) -> object:
    try:
        return json.loads(await request.body())
    except (ValueError, UnicodeDecodeError):
        return JSONResponse(_error(None, _PARSE, "Not valid JSON"), status_code=400)


def respond(reply: dict | None) -> Response:
    return Response(status_code=202) if reply is None else JSONResponse(reply)
