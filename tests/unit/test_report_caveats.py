from __future__ import annotations

from anchorty.reporting.report import _judge_caveat


def test_report_says_when_the_judge_is_not_independent():
    def usage(agent: str, judge: str) -> list[dict]:
        return [{"role": "agent", "model": agent}, {"role": "judge", "model": judge}]

    assert "same model family" in _judge_caveat(usage("gemini-3.5-flash-lite", "gemini-3.8-flash"))
    assert "different family" in _judge_caveat(usage("openai/gpt-oss-120b", "qwen/qwen3.8-27b"))
    assert "different family" in _judge_caveat(usage("gemini-3.5-flash-lite", "gemma-4-31b-it"))
