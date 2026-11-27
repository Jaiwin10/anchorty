"""Embedding backends.

`onnx-minilm`: all-MiniLM-L6-v2 executed with ONNX Runtime (shipped with ChromaDB) - same model family as
               sentence-transformers' default, ~80 MB, no PyTorch. Used in production.
`hashing`:     deterministic feature-hashing embedder for offline tests; no downloads.
"""

from __future__ import annotations

import hashlib
import threading
from typing import Protocol

import numpy as np

from valverde.utils.text import content_tokens, normalize, stems

DIM = 384


class Embedder(Protocol):
    name: str

    def embed(self, texts: list[str]) -> np.ndarray: ...


def _l2(x: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(x, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (x / norms).astype(np.float32)


class OnnxMiniLMEmbedder:
    name = "onnx-minilm"

    def __init__(self) -> None:
        try:
            from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
        except ImportError as exc:  # pragma: no cover - dependency missing
            raise RuntimeError("chromadb is required for the onnx-minilm embedder (pip install chromadb)") from exc
        self._fn = DefaultEmbeddingFunction()
        self._lock = threading.Lock()

    def embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, DIM), dtype=np.float32)
        out = []
        with self._lock:
            for i in range(0, len(texts), 64):
                out.extend(self._fn(texts[i : i + 64]))
        return _l2(np.array(out, dtype=np.float32))


class HashingEmbedder:
    name = "hashing"

    def embed(self, texts: list[str]) -> np.ndarray:
        mat = np.zeros((len(texts), DIM), dtype=np.float32)
        for row, text in enumerate(texts):
            feats = list(stems(text)) + [normalize(t)[:6] for t in content_tokens(text)]
            for f in feats:
                h = int(hashlib.md5(f.encode()).hexdigest(), 16)
                mat[row, h % DIM] += 1.0 if (h >> 9) & 1 else -1.0
        return _l2(mat)


_EMBEDDERS: dict[str, Embedder] = {}
_LOCK = threading.Lock()


def get_embedder(name: str) -> Embedder:
    with _LOCK:
        if name not in _EMBEDDERS:
            if name == "onnx-minilm":
                _EMBEDDERS[name] = OnnxMiniLMEmbedder()
            elif name == "hashing":
                _EMBEDDERS[name] = HashingEmbedder()
            else:
                raise ValueError(f"Unknown embedder '{name}'")
        return _EMBEDDERS[name]
