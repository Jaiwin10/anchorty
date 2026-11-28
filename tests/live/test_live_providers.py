"""Smoke checks against the real configured providers. Excluded by default; run with `pytest -m live`.

They cost a few dozen tokens and answer one question before a long factory run: will this key, these model routes and
this network actually work? Each role is called through the same router the factory uses.
"""

from __future__ import annotations

import pytest
from pydantic import BaseModel

from anchorty.llm import ChatMessage, get_client

pytestmark = pytest.mark.live


class _Echo(BaseModel):
    word: str


def test_primary_provider_is_reachable():
    health = {h.provider: h for h in get_client().health()}
    assert any(h.reachable for h in health.values()), {p: h.detail for p, h in health.items()}


@pytest.mark.parametrize("role", ["generator", "agent", "judge"])
def test_each_role_returns_schema_valid_json(role):
    msg = ChatMessage(role="user", content='Return ONLY this JSON object: {"word": "anchor"}')
    out, resp = get_client().structured([msg], _Echo, role, max_tokens=200)
    assert out.word.strip().lower() == "anchor"
    assert resp.provider and resp.model
