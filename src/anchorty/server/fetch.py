"""Fetches one web page that a user named, without letting them reach anything but the public internet.

The address is looked up once, every answer has to be a public address, and the connection goes to exactly that address, so
a name that changes its mind between check and use gains nothing. Redirects go through the same checks.
"""

from __future__ import annotations

import ipaddress
import os
import re
import socket
import ssl
import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit

import httpx

from anchorty.document_processing.html_text import decode_page
from anchorty.server.errors import ApiError

MAX_BYTES = 5 * 1024 * 1024
MAX_REDIRECTS = 5
DEADLINE_S = 25.0
_TYPES = {"text/html": ".html", "application/xhtml+xml": ".html", "application/pdf": ".pdf", "text/plain": ".txt", "text/markdown": ".md", "text/csv": ".csv"}
_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; Anchorty page reader)", "Accept": "text/html,application/pdf,text/plain;q=0.9,*/*;q=0.1", "Accept-Language": "en,*;q=0.5"}


@dataclass
class Fetched:
    url: str
    name: str
    data: bytes


def _refuse(code: str, message: str, **details: object) -> ApiError:
    return ApiError(422, code, message, **details)


def _public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    inner = getattr(ip, "ipv4_mapped", None) or getattr(ip, "sixtofour", None) or (ip.teredo[1] if getattr(ip, "teredo", None) else None)
    if ip.version == 6 and ip in ipaddress.ip_network("64:ff9b::/96"):
        inner = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
    return ip.is_global and not ip.is_multicast and not ip.is_reserved and (inner is None or (inner.is_global and not inner.is_multicast))


def lookup(host: str, port: int) -> list[str]:
    return list(dict.fromkeys(str(x[4][0]) for x in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)))


def clean_url(raw: str) -> str:
    raw = raw.strip()
    parts = urlsplit(raw if re.match(r"[a-z][a-z0-9+.-]*://", raw, re.I) else f"https://{raw}")
    try:
        port = parts.port
    except ValueError:
        port = -1
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password or port not in (None, 80, 443) or not raw.isprintable():
        raise _refuse("bad_address", "This is not the address of a public web page.")
    return urlunsplit((parts.scheme, parts.netloc, parts.path or "/", parts.query, ""))


def _name(url: str, ending: str) -> str:
    parts = urlsplit(url)
    tail = re.sub(r"[^\w.-]+", "-", unquote(parts.path)).strip("-.") or "home"
    tail = re.sub(r"\.(html?|php|aspx?|pdf|txt|md|csv)$", "", tail, flags=re.I)
    return f"{(parts.hostname or '').removeprefix('www.')}-{tail[-80:]}{ending}"


def fetch(url: str, resolve: Callable[[str, int], list[str]] = lookup, transport: httpx.BaseTransport | None = None) -> Fetched:
    """The page at `url`, or an ApiError that says what is wrong with it."""
    url, deadline = clean_url(url), time.monotonic() + DEADLINE_S
    proxy = os.environ.get("ANCHORTY_FETCH_PROXY") or None  # for hosts whose only way out is a proxy, which then has to block private addresses too
    trust = ssl.create_default_context() if proxy and not transport else True  # such a proxy may have a certificate of its own, known to the system
    with httpx.Client(timeout=10, transport=transport, trust_env=False, verify=trust, proxy=None if transport else proxy, follow_redirects=False) as http:
        for _ in range(MAX_REDIRECTS + 1):
            parts = urlsplit(url)
            host, port = parts.hostname or "", parts.port or (443 if parts.scheme == "https" else 80)
            try:
                addresses = resolve(host, port)
            except (OSError, UnicodeError) as exc:
                raise _refuse("page_unreachable", "This website could not be found.") from exc
            if not addresses or not all(_public(a) for a in addresses):
                raise _refuse("bad_address", "This is not the address of a public web page.")
            target, headers, extensions = url, dict(_HEADERS), {}
            if not proxy or transport:
                address = f"[{addresses[0]}]" if ":" in addresses[0] else addresses[0]
                target = urlunsplit((parts.scheme, f"{address}:{port}", parts.path, parts.query, ""))
                headers["Host"] = parts.netloc
                extensions = {"sni_hostname": host}  # the certificate is still checked against the name
            try:
                with http.stream("GET", target, headers=headers, extensions=extensions) as r:
                    if r.is_redirect and "location" in r.headers:
                        url = clean_url(urljoin(url, r.headers["location"]))
                        continue
                    if r.status_code in (404, 410):
                        raise _refuse("page_gone", "There is no page at this address.", http_status=r.status_code)
                    if r.status_code != 200:
                        raise _refuse("page_refused", "The website did not let us read this page.", http_status=r.status_code)
                    kind = r.headers.get("content-type", "text/html").split(";")[0].strip().lower()
                    if kind not in _TYPES:
                        raise _refuse("wrong_type", "This address is not a page of text or a PDF.", type=kind[:60])
                    data = bytearray()
                    for piece in r.iter_bytes():  # unpacked size, so a small compressed answer cannot grow without end
                        data += piece
                        if len(data) > MAX_BYTES:
                            raise _refuse("too_large", "This page is too large.", max_bytes=MAX_BYTES)
                        if time.monotonic() > deadline:
                            raise _refuse("page_unreachable", "This website took too long to answer.")
                    if kind != "application/pdf" and r.charset_encoding:  # only said here, so it has to go into the file
                        data = decode_page(bytes(data), r.charset_encoding).encode()
                    return Fetched(url, _name(url, _TYPES[kind]), bytes(data))
            except (httpx.HTTPError, httpx.InvalidURL) as exc:
                raise _refuse("page_unreachable", "This website could not be reached.") from exc
    raise _refuse("page_unreachable", "This address keeps sending us elsewhere.")
