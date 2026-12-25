"""The real server and worker with a simulated AI, for browser tests. Serves the built interface from web/dist.

Run from the repository root after `npm --prefix web run build`:  PYTHONPATH=src python web/e2e/server.py
"""

from __future__ import annotations

import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import httpx  # noqa: E402
import uvicorn  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402
from hosted import SimClients  # noqa: E402
from pydantic import SecretStr  # noqa: E402

from anchorty.config import Settings  # noqa: E402
from anchorty.persistence.store import Store  # noqa: E402
from anchorty.server.app import create_app  # noqa: E402
from anchorty.server.config import ServerSettings  # noqa: E402
from anchorty.server import pages  # noqa: E402
from anchorty.server.db import ServerDB  # noqa: E402
from anchorty.server.errors import ApiError  # noqa: E402
from anchorty.server.fetch import Fetched  # noqa: E402
from anchorty.server.service import Service  # noqa: E402
from anchorty.server.worker import Worker  # noqa: E402

PORT, THINKING_S = 8123, 0.4
RETURNS = ["Customers may return any item within 30 days of delivery. Refunds are paid within 5 working days.",
           "Customers may return any item within 60 days of delivery. Refunds are paid within 5 working days."]


def website(url: str) -> Fetched:
    """A shop's page that says something else from the second look on. The real fetch refuses addresses on this computer."""
    if "missing" in url:
        raise ApiError(422, "page_gone", "There is no page at this address.")
    text = RETURNS[min(len(looks), 1)]
    looks.append(url)
    return Fetched(url if url.startswith("http") else f"https://{url}", "shop-example-returns.html", f"<html><body><h1>Returns</h1><p>{text}</p></body></html>".encode())


looks: list[str] = []


class SlowClients(SimClients):
    """Answers take a moment, as with a real AI, so a build can be watched and interrupted."""

    def __init__(self, base, db):  # noqa: ANN001
        super().__init__(base, db)
        answer = self.fake.chat

        def slowly(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
            time.sleep(THINKING_S)
            return answer(*args, **kwargs)

        self.fake.chat = slowly


def google(req: httpx.Request) -> httpx.Response:
    """Google's side of signing in. The code says who it is; the browser test plays the page where a person picks an account."""
    if req.url.host == "oauth2.googleapis.com":
        return httpx.Response(200, json={"access_token": parse_qs(req.content.decode())["code"][0]})
    who = req.headers["authorization"].removeprefix("Bearer ")
    return httpx.Response(200, json={"sub": f"sub-{who}", "email": f"{who}@example.com", "name": who.title()})


if __name__ == "__main__":
    pages.fetch = website
    data = Path(tempfile.mkdtemp(prefix="anchorty-e2e-"))
    settings = Settings(data_dir=data, embedder="hashing", vector_backend="numpy", min_eval_cases=20, run_token_budget=5_000_000, llm_cache=False,
                        default_chunk_size=400, default_chunk_overlap=60)
    store = Store(settings.db_path)
    config = ServerSettings(public_url=f"http://localhost:{PORT}", secret_key=SecretStr(Fernet.generate_key().decode()), google_client_id="test", google_client_secret=SecretStr("test"))
    db = ServerDB(store, config.secret_key.get_secret_value())
    service = Service(config, settings, store, db, SlowClients(settings, db))
    threading.Thread(target=Worker(service, poll_s=0.1).run, daemon=True).start()
    uvicorn.run(create_app(service, google_transport=httpx.MockTransport(google)), host="127.0.0.1", port=PORT, log_level="warning")
