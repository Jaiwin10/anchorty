"""Vector store abstraction with ChromaDB (persistent, default) and NumPy (in-memory) implementations."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

import numpy as np

from valverde.utils.logging import get_logger

log = get_logger("retrieval.store")


class VectorStore(Protocol):
    backend: str

    def add(self, ids: list[str], vectors: np.ndarray, documents: list[str], metadatas: list[dict]) -> None: ...

    def query(self, vector: np.ndarray, k: int) -> list[tuple[str, float]]: ...

    def count(self) -> int: ...


class NumpyStore:
    backend = "numpy"

    def __init__(self) -> None:
        self._ids: list[str] = []
        self._mat = np.zeros((0, 0), dtype=np.float32)

    def add(self, ids: list[str], vectors: np.ndarray, documents: list[str], metadatas: list[dict]) -> None:
        self._ids.extend(ids)
        self._mat = vectors if self._mat.size == 0 else np.vstack([self._mat, vectors])

    def query(self, vector: np.ndarray, k: int) -> list[tuple[str, float]]:
        if not self._ids:
            return []
        sims = self._mat @ vector.astype(np.float32)
        top = np.argsort(-sims)[:k]
        return [(self._ids[i], float(sims[i])) for i in top]

    def count(self) -> int:
        return len(self._ids)


class ChromaStore:
    backend = "chroma"

    def __init__(self, path: Path, collection: str = "knowledge_base", reset: bool = False):
        import chromadb
        from chromadb.config import Settings as ChromaSettings

        path.mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(path=str(path), settings=ChromaSettings(anonymized_telemetry=False))
        if reset:
            try:
                self._client.delete_collection(collection)
            except Exception as exc:  # collection absent is the normal case on first build
                log.debug("delete_collection(%s): %s", collection, exc)
        self._col = self._client.get_or_create_collection(
            name=collection, metadata={"hnsw:space": "cosine"}, embedding_function=None
        )

    def add(self, ids: list[str], vectors: np.ndarray, documents: list[str], metadatas: list[dict]) -> None:
        clean_meta = [{k: v for k, v in m.items() if isinstance(v, (str, int, float, bool))} for m in metadatas]
        for i in range(0, len(ids), 500):
            self._col.add(
                ids=ids[i : i + 500],
                embeddings=vectors[i : i + 500].tolist(),
                documents=documents[i : i + 500],
                metadatas=clean_meta[i : i + 500],
            )

    def query(self, vector: np.ndarray, k: int) -> list[tuple[str, float]]:
        n = self.count()
        if n == 0:
            return []
        res = self._col.query(query_embeddings=[vector.tolist()], n_results=min(k, n), include=["distances"])
        ids, dists = res["ids"][0], res["distances"][0]
        return [(cid, float(1.0 - d)) for cid, d in zip(ids, dists, strict=True)]

    def count(self) -> int:
        return int(self._col.count())


def make_store(backend: str, path: Path, reset: bool = False) -> VectorStore:
    if backend == "chroma":
        try:
            return ChromaStore(path, reset=reset)
        except Exception as exc:  # e.g. sqlite too old on a host; degrade loudly, not silently
            log.warning("ChromaDB unavailable (%s: %s); falling back to in-memory NumPy store", type(exc).__name__, exc)
            return NumpyStore()
    if backend == "numpy":
        return NumpyStore()
    raise ValueError(f"Unknown vector backend '{backend}'")
