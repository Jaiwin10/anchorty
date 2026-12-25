"""Request limits held in the web process: how often, and how large."""

from __future__ import annotations

import threading
import time
from collections import OrderedDict, deque

from starlette.middleware.gzip import GZipMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from anchorty.server.config import ServerSettings
from anchorty.server.errors import ApiError

MAX_SUBJECTS = 20_000


class RateLimit:
    """At most `limit` uses per `window_s` for each subject."""

    def __init__(self, limit: int, window_s: float, clock=time.monotonic):  # noqa: ANN001
        self.limit, self.window_s, self._clock = limit, window_s, clock
        self._uses: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    def use(self, subject: str) -> None:
        now = self._clock()
        with self._lock:
            uses = self._uses.setdefault(subject, deque())
            self._uses.move_to_end(subject)
            while len(self._uses) > MAX_SUBJECTS:
                self._uses.popitem(last=False)
            while uses and now - uses[0] >= self.window_s:
                uses.popleft()
            if len(uses) >= self.limit:
                raise ApiError(429, "too_fast", "Too many requests. Wait a moment and try again.", retry_after_s=round(self.window_s - (now - uses[0])) + 1)
            uses.append(now)


def visitor_address(request: Request, cfg: ServerSettings) -> str:
    """The visitor's address. X-Forwarded-For is only believed for as many hops as we have proxies: the rest is typed in by anyone."""
    if cfg.visitor_header and (named := request.headers.get(cfg.visitor_header, "").strip()):
        return named
    hops = [h.strip() for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]
    if cfg.trusted_proxies and len(hops) >= cfg.trusted_proxies:
        return hops[-cfg.trusted_proxies]
    return request.client.host if request.client else "unknown"


class BodyLimit:
    """Refuses a request body over the limit while it is arriving, whatever its headers claim."""

    def __init__(self, app: ASGIApp, max_bytes: int):
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        refusal = JSONResponse(ApiError(413, "too_large", "This upload is too large.", max_bytes=self.max_bytes).body(), status_code=413)
        declared = dict(scope["headers"]).get(b"content-length", b"0")
        if declared.isdigit() and int(declared) > self.max_bytes:
            await refusal(scope, receive, send)
            return
        got, started, refused = 0, False, False

        async def counted() -> Message:
            nonlocal got, refused
            message = await receive()
            got += len(message.get("body", b""))
            if got > self.max_bytes:
                refused = True
                return {"type": "http.disconnect"}
            return message

        async def watched(message: Message) -> None:
            nonlocal started
            if refused and not started:
                return
            started = True
            await send(message)

        try:
            await self.app(scope, counted, watched)
        except Exception:
            if not refused:
                raise
        if refused and not started:
            await refusal(scope, receive, send)


class CompressWeb:
    """Sends the interface's own text files compressed. API answers stay as they are: they can hold secrets next to text
    that others chose, which compression would make guessable from the size, and live events must not be held back."""

    TEXT = (".js", ".css", ".html", ".svg", ".json", ".map", ".webmanifest")

    def __init__(self, app: ASGIApp):
        self.plain, self.compressed = app, GZipMiddleware(app, minimum_size=1000)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        web = scope["type"] == "http" and not path.startswith("/api/") and (path.endswith(self.TEXT) or "." not in path.rsplit("/", 1)[-1])
        await (self.compressed if web else self.plain)(scope, receive, send)
