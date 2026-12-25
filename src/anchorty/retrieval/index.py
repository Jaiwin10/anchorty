"""KnowledgeIndex: chunks + embeddings + vector store + BM25, persisted per agent and rebuilt when stale."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from anchorty.document_processing.chunker import Chunk, chunk_documents
from anchorty.document_processing.loaders import LoadedDocument
from anchorty.retrieval.bm25 import BM25
from anchorty.retrieval.embedder import get_embedder
from anchorty.retrieval.vectorstore import NumpyStore, VectorStore, make_store
from anchorty.schemas.agent import ChunkingConfig, EmbeddingConfig
from anchorty.utils.jsonx import stable_hash
from anchorty.utils.logging import get_logger
from anchorty.utils.text import sha256_text

log = get_logger("retrieval.index")


def index_fingerprint(docs: list[LoadedDocument], chunking: ChunkingConfig, embedding: EmbeddingConfig) -> str:
    return stable_hash(
        {
            "docs": sorted([d.sha256, sha256_text(d.text)] for d in docs if d.ok),  # a file can read differently one day: scans, a better reader
            "chunking": chunking.model_dump(),
            "embedder": embedding.embedder,
            "model": embedding.model_name,
        }
    )


@dataclass
class KnowledgeIndex:
    chunks: list[Chunk]
    embeddings: np.ndarray
    store: VectorStore
    fingerprint: str
    embedder_name: str
    build_seconds: float = 0.0
    _by_id: dict[str, int] = field(default_factory=dict, repr=False)
    _bm25: BM25 | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        self._by_id = {c.chunk_id: i for i, c in enumerate(self.chunks)}
        self._bm25 = BM25([c.text for c in self.chunks])

    # ------------------------------------------------------------ accessors
    def chunk(self, chunk_id: str) -> Chunk | None:
        i = self._by_id.get(chunk_id)
        return self.chunks[i] if i is not None else None

    def chunks_for_source(self, source: str) -> list[Chunk]:
        return [c for c in self.chunks if c.source == source]

    @property
    def sources(self) -> list[str]:
        return sorted({c.source for c in self.chunks})

    def embed_query(self, text: str) -> np.ndarray:
        return get_embedder(self.embedder_name).embed([text])[0]

    def all_similarities(self, qvec: np.ndarray) -> np.ndarray:
        return self.embeddings @ qvec

    def bm25_scores(self, query: str) -> list[float]:
        assert self._bm25 is not None
        return self._bm25.scores(query)

    def stats(self) -> dict:
        by_source: dict[str, int] = {}
        for c in self.chunks:
            by_source[c.source] = by_source.get(c.source, 0) + 1
        return {
            "chunks": len(self.chunks),
            "sources": by_source,
            "backend": self.store.backend,
            "embedder": self.embedder_name,
            "fingerprint": self.fingerprint,
            "avg_chunk_chars": int(np.mean([len(c.text) for c in self.chunks])) if self.chunks else 0,
            "build_seconds": round(self.build_seconds, 2),
        }

    # -------------------------------------------------------- construction
    @classmethod
    def build(
        cls,
        docs: list[LoadedDocument],
        chunking: ChunkingConfig,
        embedding: EmbeddingConfig,
        index_dir: Path | None,
    ) -> KnowledgeIndex:
        t0 = time.perf_counter()
        chunks = chunk_documents(docs, chunking)
        if not chunks:
            raise ValueError("No readable content to index: every document was empty, unsupported or failed to load")
        embedder = get_embedder(embedding.embedder)
        vecs = embedder.embed([c.text for c in chunks])
        fp = index_fingerprint(docs, chunking, embedding)
        if index_dir is not None:
            store = make_store(embedding.backend, index_dir / "chroma", reset=True)
        else:
            store = NumpyStore()
        store.add(
            [c.chunk_id for c in chunks],
            vecs,
            [c.text for c in chunks],
            [{"source": c.source, "doc_id": c.doc_id, "page": c.page or 0} for c in chunks],
        )
        idx = cls(chunks, vecs, store, fp, embedder.name, build_seconds=time.perf_counter() - t0)
        if index_dir is not None:
            idx.save(index_dir)
        log.info("Built index: %d chunks from %d docs in %.1fs (%s)", len(chunks), len({c.source for c in chunks}), idx.build_seconds, store.backend)
        return idx

    def save(self, index_dir: Path) -> None:
        index_dir.mkdir(parents=True, exist_ok=True)
        with (index_dir / "chunks.jsonl").open("w", encoding="utf-8") as fh:
            for c in self.chunks:
                fh.write(json.dumps(c.to_dict(), ensure_ascii=False) + "\n")
        np.save(index_dir / "embeddings.npy", self.embeddings)
        (index_dir / "manifest.json").write_text(
            json.dumps({"fingerprint": self.fingerprint, "embedder": self.embedder_name, "backend": self.store.backend}),
            encoding="utf-8",
        )

    @classmethod
    def load(cls, index_dir: Path, backend: str) -> KnowledgeIndex:
        manifest = json.loads((index_dir / "manifest.json").read_text(encoding="utf-8"))
        chunks = [Chunk.from_dict(json.loads(line)) for line in (index_dir / "chunks.jsonl").read_text(encoding="utf-8").splitlines() if line]
        vecs = np.load(index_dir / "embeddings.npy")
        store = make_store(backend, index_dir / "chroma", reset=False)
        if store.count() != len(chunks):  # e.g. NumPy fallback or partially written Chroma dir
            store = make_store(backend, index_dir / "chroma", reset=True)
            store.add([c.chunk_id for c in chunks], vecs, [c.text for c in chunks], [{"source": c.source} for c in chunks])
        return cls(chunks, vecs, store, manifest["fingerprint"], manifest["embedder"])

    @classmethod
    def load_or_build(
        cls,
        docs: list[LoadedDocument],
        chunking: ChunkingConfig,
        embedding: EmbeddingConfig,
        index_dir: Path,
    ) -> KnowledgeIndex:
        fp = index_fingerprint(docs, chunking, embedding)
        manifest = index_dir / "manifest.json"
        if manifest.exists():
            try:
                if json.loads(manifest.read_text(encoding="utf-8")).get("fingerprint") == fp:
                    return cls.load(index_dir, embedding.backend)
            except (OSError, json.JSONDecodeError, KeyError, ValueError) as exc:
                log.warning("Index at %s unreadable (%s); rebuilding", index_dir, exc)
        return cls.build(docs, chunking, embedding, index_dir)
