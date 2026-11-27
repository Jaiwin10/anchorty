"""Client-side throttling that respects RPM/TPM limits and adapts to provider rate-limit headers."""

from __future__ import annotations

import re
import threading
import time
from collections import deque

_DURATION_RE = re.compile(r"(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m(?!s))?(?:(\d+(?:\.\d+)?)s)?(?:(\d+(?:\.\d+)?)ms)?")


def parse_duration(value: str | None) -> float | None:
    """Parse Groq-style durations: '7.66s', '2m59.56s', '1h2m3s', '120ms', or plain seconds."""
    if not value:
        return None
    value = value.strip()
    try:
        return float(value)
    except ValueError:
        pass
    m = _DURATION_RE.fullmatch(value)
    if not m or not any(m.groups()):
        return None
    h, mins, s, ms = (float(g) if g else 0.0 for g in m.groups())
    return h * 3600 + mins * 60 + s + ms / 1000


class RateLimiter:
    """Sliding-window limiter for one (provider, model) pair."""

    def __init__(self, rpm: int, tpm: int, clock=time.monotonic, sleep=time.sleep):
        self.rpm = rpm
        self.tpm = tpm
        self._clock = clock
        self._sleep = sleep
        self._requests: deque[float] = deque()
        self._tokens: deque[tuple[float, int]] = deque()
        self._blocked_until = 0.0
        self._lock = threading.Lock()
        self.total_wait_s = 0.0

    def _prune(self, now: float) -> None:
        while self._requests and now - self._requests[0] >= 60:
            self._requests.popleft()
        while self._tokens and now - self._tokens[0][0] >= 60:
            self._tokens.popleft()

    def _wait_needed(self, now: float, est_tokens: int) -> float:
        self._prune(now)
        waits = [self._blocked_until - now]
        if len(self._requests) >= self.rpm:
            waits.append(60 - (now - self._requests[0]))
        used = sum(t for _, t in self._tokens)
        if self._tokens and used + est_tokens > self.tpm:
            # wait until enough of the window has expired
            need = used + est_tokens - self.tpm
            freed = 0
            for ts, tok in self._tokens:
                freed += tok
                if freed >= need:
                    waits.append(60 - (now - ts))
                    break
        return max(0.0, *waits)

    def acquire(self, est_tokens: int) -> float:
        """Block until a request of `est_tokens` fits; returns seconds waited."""
        waited = 0.0
        while True:
            with self._lock:
                now = self._clock()
                wait = self._wait_needed(now, est_tokens)
                if wait <= 0:
                    self._requests.append(now)
                    self._tokens.append((now, est_tokens))
                    self.total_wait_s += waited
                    return waited
            wait = min(wait, 30.0)
            self._sleep(wait)
            waited += wait

    def record_actual(self, est_tokens: int, actual_tokens: int) -> None:
        """Replace the latest estimate with the real token count."""
        with self._lock:
            for i in range(len(self._tokens) - 1, -1, -1):
                ts, tok = self._tokens[i]
                if tok == est_tokens:
                    self._tokens[i] = (ts, actual_tokens)
                    break

    def update_from_headers(self, headers: dict[str, str]) -> None:
        remaining = headers.get("x-ratelimit-remaining-tokens")
        reset = parse_duration(headers.get("x-ratelimit-reset-tokens"))
        if remaining is not None and reset is not None:
            try:
                if int(float(remaining)) < 300:
                    with self._lock:
                        self._blocked_until = max(self._blocked_until, self._clock() + reset)
            except ValueError:
                pass

    def block_for(self, seconds: float) -> None:
        with self._lock:
            self._blocked_until = max(self._blocked_until, self._clock() + seconds)
