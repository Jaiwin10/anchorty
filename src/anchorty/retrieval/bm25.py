"""Small BM25 implementation for lexical retrieval (part numbers, codes and exact terms that embeddings blur)."""

from __future__ import annotations

import math
from collections import Counter

from anchorty.utils.text import tokens


def _terms(text: str) -> list[str]:
    toks = tokens(text)
    # keep codes like "PN-4471" whole and also as their parts
    extra = [p for t in toks if "-" in t for p in t.split("-") if p]
    return toks + extra


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.4, b: float = 0.75):
        self.k1, self.b = k1, b
        self._tfs = [Counter(_terms(d)) for d in docs]
        self._lens = [sum(tf.values()) for tf in self._tfs]
        self._avg = (sum(self._lens) / len(self._lens)) if self._lens else 0.0
        df: Counter = Counter()
        for tf in self._tfs:
            df.update(tf.keys())
        n = len(docs)
        self._idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query: str) -> list[float]:
        q = [t for t in _terms(query) if t in self._idf]
        out = []
        for tf, length in zip(self._tfs, self._lens, strict=True):
            s = 0.0
            for t in q:
                f = tf.get(t, 0)
                if f:
                    denom = f + self.k1 * (1 - self.b + self.b * length / (self._avg or 1))
                    s += self._idf[t] * f * (self.k1 + 1) / denom
            out.append(s)
        return out
