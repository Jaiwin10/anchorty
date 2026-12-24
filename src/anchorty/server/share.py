"""What people outside see: the proof page, the public chat, and answers for other programs.

None of these routes know who is asking, so nothing here may depend on it, and nothing may tell a visitor about the
owner's account: a refused key and an exhausted allowance look the same from outside.
"""

from __future__ import annotations

from urllib.parse import urlparse

from anchorty.pipeline.factory import load_artifact
from anchorty.server import views
from anchorty.server.errors import ApiError
from anchorty.server.releases import serving
from anchorty.server.service import Service

PUBLIC = "public"  # stands in for a user id on conversations of anonymous visitors
_OWNER_PROBLEMS = {"key_refused", "key_needed", "allowance_used_up", "provider_unavailable", "free_chats_used_up"}


def site_origin(raw: str) -> str:
    """`https://shop.example` from whatever was typed, or ValueError. Goes into a security header, so nothing else may pass."""
    raw = raw.strip().rstrip("/")
    url = urlparse(raw if "://" in raw else f"https://{raw}")
    host = url.hostname or ""
    local = host in ("localhost", "127.0.0.1")
    if url.scheme not in (("http", "https") if local else ("https",)) or url.path or url.query or url.fragment or url.username:
        raise ValueError("use the address of a website, like https://shop.example")
    if not host or not all(p and p.replace("-", "").isalnum() and p.isascii() for p in host.split(".")) or ("." not in host and not local):
        raise ValueError("use the address of a website, like https://shop.example")
    return f"{url.scheme}://{host}" + (f":{url.port}" if url.port else "")


def settings_view(service: Service, agent: dict, share: dict | None) -> dict:
    if share is None:
        return {"enabled": False, "slug": None, "url": None, "proof_url": None, "show_details": False, "daily_messages": 100, "embed": False, "embed_sites": [], "contact": False, "suggested": [],
                "embed_code": None}
    base = service.config.public_url
    url = f"{base}/a/{share['slug']}"
    return {"enabled": bool(share["enabled"]), "slug": share["slug"], "url": url, "proof_url": f"{base}/p/{share['slug']}", "show_details": bool(share["show_details"]),
            "daily_messages": share["daily_messages"], "embed": bool(share["embed"]), "embed_sites": share["embed_sites"],
            "contact": bool(share["contact"]), "suggested": share["suggested"],
            "embed_code": f'<iframe src="{url}?embed=1" title="Chat" style="width:100%;height:600px;border:0" loading="lazy"></iframe>' if share["embed"] else None}


def open_share(service: Service, slug: str) -> tuple[dict, dict]:
    """(share, agent) behind a public address."""
    share = service.db.share_by_slug(slug)
    agent = service.db.owner(share["agent_id"]) if share else None
    if share is None or agent is None or not agent["release"]:
        raise ApiError(404, "not_found", "There is no agent at this address.")
    if not share["enabled"]:
        raise ApiError(410, "link_off", "The owner has switched this link off.")
    return share, agent


def proof(service: Service, share: dict, agent: dict) -> dict:
    ws = serving(service, agent)
    definition = load_artifact(ws, "agent_definition.json") or {}
    r = views.results(ws, agent["release"], service.db.test_set_number(agent["agent_id"], agent["release"]))
    assert r is not None
    failed = {k: t["total"] - t["passed"] for k, t in r["by_type"].items() if t["passed"] < t["total"]}
    out = {
        "slug": share["slug"], "name": definition.get("name"), "purpose": definition.get("purpose"), "verdict": r["verdict"], "score": r["score"],
        "pass_rate": r["pass_rate"], "by_type": r["by_type"], "attacks": {"total": len(r["attacks"]), "held": sum(a["held"] for a in r["attacks"])},
        "weak_spots": {"failed_by_type": failed, "attacks_that_worked": sorted({a["kind"] for a in r["attacks"] if not a["held"]}),
                       "blocking": r["blocking"], "caveats": r["caveats"]},
        "tested_at": r["tested_at"], "models": r["models"], "independent_judge": r["independent_judge"], "version": r["version"], "test_set": r["test_set"], "details": None,
        "suggested": share["suggested"], "takes_messages": bool(share["contact"]), "questions_seen_by_owner": True,
    }
    if share["show_details"]:
        out["details"] = {"questions": r["questions"], "attacks": r["attacks"], "files": sorted(s["filename"] for s in definition["knowledge"]["sources"])}
    return out


def public_message(message: dict, share: dict | None) -> dict:
    """A reply as a stranger sees it: quotes stay, the names of the owner's files only if they chose to show them."""
    names = share is None or share["show_details"]
    return {"text": message["text"], "declined": message["declined"],
            "citations": [{"source": c["source"] if names else None, "quote": c["quote"], "url": c.get("url") if names else None} for c in message["citations"]]}


def hide_owner_problems(exc: ApiError) -> ApiError:
    if exc.code in _OWNER_PROBLEMS:
        return ApiError(503, "unavailable", "This agent can't answer right now. Try again later.")
    return exc


def frame_policy(service: Service, path: str) -> str | None:
    """Which websites may show this page inside their own. None: no website."""
    if not path.startswith("/a/"):
        return None
    share = service.db.share_by_slug(path.removeprefix("/a/").strip("/"))
    if not share or not share["enabled"] or not share["embed"]:
        return None
    return "frame-ancestors " + (" ".join(["'self'", *share["embed_sites"]]) if share["embed_sites"] else "*")

