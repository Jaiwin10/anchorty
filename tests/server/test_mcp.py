"""Another AI app uses an agent as a tool."""

from __future__ import annotations

import pytest
from test_api import _code, app, browser  # noqa: F401 - fixtures
from test_share import ASK, owner  # noqa: F401 - fixtures


@pytest.fixture
def rpc(owner, browser):  # noqa: ANN001, ANN201, F811
    c, url = owner
    key = c.post(f"{url}/api-keys", json={"name": "claude", "daily_messages": 2}).json()["key"]
    app_ = browser()

    def call(method: str, params: dict | None = None, **kw):  # noqa: ANN003, ANN202
        body = {"jsonrpc": "2.0", "id": 1, "method": method, **({"params": params} if params is not None else {}), **kw}
        return app_.post("/api/v1/mcp", json=body, headers={"authorization": f"Bearer {key}", "accept": "application/json, text/event-stream"})

    call.app, call.key = app_, key
    return call


def test_handshake_and_tool_description(rpc):
    hello = rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}).json()["result"]
    assert hello["protocolVersion"] == "2025-03-26" and "tools" in hello["capabilities"]
    assert rpc("initialize", {"protocolVersion": "1999-01-01"}).json()["result"]["protocolVersion"] == "2025-06-18"
    done = rpc.app.post("/api/v1/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers={"authorization": f"Bearer {rpc.key}"})
    assert done.status_code == 202 and done.content == b""
    [tool] = rpc("tools/list").json()["result"]["tools"]
    assert tool["name"] == "ask" and "annual leave" in tool["description"] and tool["inputSchema"]["required"] == ["question"]
    assert rpc("ping").json()["result"] == {}


def test_asking_following_up_and_running_out(rpc):
    first = rpc("tools/call", {"name": "ask", "arguments": {"question": ASK["text"]}}).json()["result"]
    assert first["isError"] is False and "24" in first["structuredContent"]["answer"] and "leave_policy.txt" in first["content"][0]["text"]
    again = rpc("tools/call", {"name": "ask", "arguments": {"question": "And sick leave for shore staff?", "chat_id": first["structuredContent"]["chat_id"]}}).json()
    assert again["result"]["structuredContent"]["chat_id"] == first["structuredContent"]["chat_id"]
    over = rpc("tools/call", {"name": "ask", "arguments": {"question": ASK["text"]}}).json()["result"]
    assert over["isError"] is True and "limit" in over["content"][0]["text"]


def test_wrong_requests_get_proper_errors(rpc):
    assert rpc("resources/list").json()["error"]["code"] == -32601
    assert rpc("tools/call", {"name": "delete_everything"}).json()["error"]["code"] == -32602
    assert rpc("tools/call", {"name": "ask", "arguments": {"question": 5}}).json()["result"]["isError"] is True
    auth = {"authorization": f"Bearer {rpc.key}"}
    assert rpc.app.post("/api/v1/mcp", content=b"{nope", headers=auth).json()["error"]["code"] == -32700
    assert rpc.app.post("/api/v1/mcp", json=[1, 2], headers=auth).json()["error"]["code"] == -32600
    refused = rpc.app.post("/api/v1/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert _code(refused) == (401, "key_refused") and refused.headers["www-authenticate"] == "Bearer"
    assert rpc.app.get("/api/v1/mcp").status_code == 405
