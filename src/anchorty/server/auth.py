"""Who is asking: guest sessions, Google sign-in, and protection against other sites using a visitor's cookie."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
from urllib.parse import urlencode, urlparse

import httpx
from cryptography.fernet import Fernet, InvalidToken
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response

from anchorty.server.config import ServerSettings
from anchorty.server.errors import ApiError
from anchorty.server.service import Service

GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_USER = "https://openidconnect.googleapis.com/v1/userinfo"
SIGN_IN_S = 600
_LOCAL = ("localhost", "127.0.0.1")


def session_cookie(cfg: ServerSettings) -> str:
    return "__Host-anchorty" if cfg.secure else "anchorty"


def _flow_cookie(cfg: ServerSettings) -> str:
    return session_cookie(cfg) + "-signin"


def set_session(response: Response, cfg: ServerSettings, token: str, expires: float) -> None:
    response.set_cookie(session_cookie(cfg), token, max_age=max(0, int(expires - time.time())), httponly=True, secure=cfg.secure, samesite="lax", path="/")


def current_user(request: Request, service: Service) -> dict | None:
    token = request.cookies.get(session_cookie(service.config))
    user = service.db.session_user(token) if token else None
    return None if user and user["expires_at"] and user["expires_at"] < time.time() else user


def refuse_other_sites(request: Request, cfg: ServerSettings) -> None:
    """Browsers name the page a changing request came from. Anything but our own is refused, on top of SameSite cookies."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    origin = request.headers.get("origin")
    if origin is None:
        if request.headers.get("sec-fetch-site", "same-origin") in ("same-origin", "none"):
            return
    elif origin == cfg.public_url or (urlparse(cfg.public_url).hostname in _LOCAL and urlparse(origin).hostname in _LOCAL):
        return
    raise ApiError(403, "wrong_origin", "This request came from another website.")


def _safe_next(path: str) -> str:
    """Only a path on this site, never another address."""
    return path if path.startswith("/") and not path.startswith(("//", "/\\")) and path.isprintable() else "/"


class GoogleSignIn:
    def __init__(self, service: Service, transport: httpx.BaseTransport | None = None):
        self.s = service
        self._box = Fernet(service.config.secret_key.get_secret_value().encode())
        self._http = httpx.Client(timeout=15, transport=transport)

    @property
    def _redirect_uri(self) -> str:
        return f"{self.s.config.public_url}/api/v1/auth/google/callback"

    def start(self, next_path: str) -> Response:
        cfg = self.s.config
        if not cfg.google_enabled:
            raise ApiError(404, "sign_in_off", "Signing in is not set up on this site.")
        state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        query = urlencode({"client_id": cfg.google_client_id, "redirect_uri": self._redirect_uri, "response_type": "code", "scope": "openid email profile",
                           "state": state, "code_challenge": challenge, "code_challenge_method": "S256", "prompt": "select_account"})
        response = RedirectResponse(f"{GOOGLE_AUTH}?{query}", status_code=302)
        flow = self._box.encrypt(json.dumps({"state": state, "verifier": verifier, "next": _safe_next(next_path)}).encode()).decode()
        response.set_cookie(_flow_cookie(cfg), flow, max_age=SIGN_IN_S, httponly=True, secure=cfg.secure, samesite="lax", path="/")
        return response

    def finish(self, request: Request, code: str, state: str) -> Response:
        cfg = self.s.config
        try:
            flow = json.loads(self._box.decrypt(request.cookies.get(_flow_cookie(cfg), "").encode(), ttl=SIGN_IN_S))
        except (InvalidToken, ValueError):
            return self._back("/", "expired")
        if not state or not secrets.compare_digest(flow["state"], state):
            return self._back("/", "expired")
        if not code:
            return self._back(flow["next"], "cancelled")
        try:
            tokens = self._http.post(GOOGLE_TOKEN, data={
                "code": code, "client_id": cfg.google_client_id, "client_secret": cfg.google_client_secret.get_secret_value(),
                "redirect_uri": self._redirect_uri, "grant_type": "authorization_code", "code_verifier": flow["verifier"]})
            tokens.raise_for_status()
            who = self._http.get(GOOGLE_USER, headers={"Authorization": f"Bearer {tokens.json()['access_token']}"})
            who.raise_for_status()
            person = who.json()
            sub = str(person["sub"])
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            return self._back(flow["next"], "failed")
        before = current_user(request, self.s)
        user = self.s.db.sign_in(sub, str(person.get("email", "")), str(person.get("name", "")), before["id"] if before else None)
        token, expires = self.s.db.open_session(user, cfg.session_days)  # always a new session, never the guest's
        response = self._back(flow["next"])
        set_session(response, cfg, token, expires)
        return response

    def _back(self, path: str, problem: str | None = None) -> Response:
        joiner = "&" if "?" in path else "?"
        response = RedirectResponse(path + (f"{joiner}sign_in={problem}" if problem else ""), status_code=302)
        response.delete_cookie(_flow_cookie(self.s.config), path="/", secure=self.s.config.secure, httponly=True, samesite="lax")
        return response
