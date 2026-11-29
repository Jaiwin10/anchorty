from __future__ import annotations

from anchorty.config.settings import Settings, _from_env


def test_optional_stages_can_be_switched_off_from_the_environment(monkeypatch):
    monkeypatch.setenv("ANCHORTY_ENABLE_TOURNAMENT", "false")
    monkeypatch.setenv("ANCHORTY_ENABLE_REDTEAM", "0")
    s = Settings(**_from_env())
    assert s.enable_tournament is False and s.enable_redteam is False


def test_review_defaults_skip_the_tournament_but_keep_the_red_team(monkeypatch):
    monkeypatch.delenv("ANCHORTY_ENABLE_TOURNAMENT", raising=False)
    monkeypatch.delenv("ANCHORTY_ENABLE_REDTEAM", raising=False)
    s = Settings(**_from_env())
    assert s.enable_tournament is False and s.enable_redteam is True
