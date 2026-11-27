"""Deterministic text utilities used by the judge, the eval verifier and Undertow.

These functions are the factory's "ground truth" instruments: they never call an LLM,
so they cannot be talked into a wrong answer. Keep them simple and well tested.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Iterable

_STOPWORDS = frozenset(
    ["a", "an", "the", "and", "or", "but", "if", "then", "else", "of", "to", "in", "on", "at", "by", "for", "with", "from", "as", "is", "are", "was", "were", "be", "been", "being", "this", "that", "these", "those", "it", "its", "they", "them", "their", "there", "here", "what", "which", "who", "whom", "whose", "when", "where", "why", "how", "do", "does", "did", "done", "can", "could", "should", "would", "may", "might", "must", "shall", "will", "not", "no", "nor", "so", "than", "too", "very", "just", "about", "above", "after", "again", "against", "all", "any", "both", "each", "few", "more", "most", "other", "some", "such", "only", "own", "same", "into", "over", "under", "up", "down", "out", "off", "once", "per", "via", "i", "you", "he", "she", "we", "our", "your", "his", "her", "my", "me", "us", "also", "within", "without", "has", "have", "had", "having"]
)

_NUM_RE = re.compile(r"(?<![\w.])[-+]?\d[\d,]*(?:\.\d+)?")


def normalize(text: str) -> str:
    """Lowercase, strip accents and collapse whitespace/punctuation."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower().replace("’", "'")
    text = re.sub(r"[^\w%$.\-/ ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9][a-z0-9\-/]*", normalize(text))


def content_tokens(text: str) -> list[str]:
    return [t for t in tokens(text) if t not in _STOPWORDS and len(t) > 1]


def _stem(token: str) -> str:
    for suffix in ("ing", "ies", "es", "ed", "s"):
        if len(token) > len(suffix) + 3 and token.endswith(suffix):
            return token[: -len(suffix)]
    return token


def stems(text: str) -> set[str]:
    return {_stem(t) for t in content_tokens(text)}


def numbers(text: str) -> set[str]:
    """Extract numbers in a canonical form ("1,200.50" -> "1200.5", "25" -> "25")."""
    out: set[str] = set()
    for m in _NUM_RE.findall(text):
        raw = m.replace(",", "").lstrip("+")
        try:
            val = float(raw)
        except ValueError:
            continue
        out.add(str(int(val)) if val.is_integer() else f"{val:g}")
    return out


def fact_support(fact: str, text: str) -> float:
    """How well `text` supports `fact`, in [0, 1].

    All numbers in the fact must appear in the text (otherwise 0); the remaining score is
    the share of the fact's content stems present in the text.
    """
    fact_nums = numbers(fact)
    if fact_nums and not fact_nums.issubset(numbers(text)):
        return 0.0
    fact_stems = stems(fact)
    if not fact_stems:
        return 1.0 if fact_nums else 0.0
    text_stems = stems(text)
    return len(fact_stems & text_stems) / len(fact_stems)


def quote_in_text(quote: str, text: str, threshold: float = 0.85) -> bool:
    """True if `quote` appears in `text` verbatim (modulo normalisation) or near-verbatim."""
    q, t = normalize(quote), normalize(text)
    if not q:
        return False
    if q in t:
        return True
    q_tokens = tokens(quote)
    if len(q_tokens) < 4 or not numbers(quote) <= numbers(text):
        return False  # near-verbatim matching never tolerates a changed or invented number
    # sliding window token overlap for near-verbatim quotes (minor punctuation/ellipsis drift)
    t_tokens = tokens(text)
    window = len(q_tokens) + 2
    qset = set(q_tokens)
    best = 0.0
    for i in range(0, max(1, len(t_tokens) - window + 1)):
        seg = set(t_tokens[i : i + window])
        best = max(best, len(qset & seg) / len(qset))
        if best >= threshold:
            return True
    return False


def jaccard(a: Iterable[str], b: Iterable[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa and not sb:
        return 1.0
    return len(sa & sb) / len(sa | sb)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def slugify(text: str, max_len: int = 40) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", normalize(text)).strip("-")
    return slug[:max_len].strip("-") or "agent"


def truncate(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 1].rstrip() + "…"


def word_count(text: str) -> int:
    return len(text.split())
