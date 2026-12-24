"""Retriever: vector or hybrid (vector + BM25 via reciprocal-rank fusion) search with full diagnostics."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from anchorty.document_processing.chunker import Chunk
from anchorty.retrieval.index import KnowledgeIndex
from anchorty.schemas.agent import RetrievalConfig

RRF_K = 60
EVIDENCE_CHARS = 1400  # per passage; the judge must see exactly what the agent saw, or it fails answers it cannot check


@dataclass
class Hit:
    chunk: Chunk
    rank: int
    fused_score: float
    vector_score: float
    bm25_score: float
    bm25_rank: int | None


@dataclass
class RetrievalResult:
    query: str
    hits: list[Hit]
    diagnostics: dict = field(default_factory=dict)

    @property
    def sources(self) -> list[str]:
        seen: list[str] = []
        for h in self.hits:
            if h.chunk.source not in seen:
                seen.append(h.chunk.source)
        return seen

    def context_block(self, max_chars_per_chunk: int = EVIDENCE_CHARS) -> str:
        if not self.hits:
            return "(no relevant evidence was retrieved from the knowledge base)"
        parts = []
        for h in self.hits:
            text = h.chunk.text if len(h.chunk.text) <= max_chars_per_chunk else h.chunk.text[:max_chars_per_chunk] + "…"
            parts.append(f"{h.chunk.header()} (relevance {h.vector_score:.2f})\n{text}")
        return "\n\n".join(parts)


class Retriever:
    def __init__(self, index: KnowledgeIndex):
        self.index = index

    def _ranked(self, query: str, cfg: RetrievalConfig, qvec: np.ndarray | None = None) -> tuple[list[tuple[int, float, float, float, int | None]], dict]:
        """Full ranking over all chunks: (chunk_idx, fused, vec_score, bm25_score, bm25_rank)."""
        idx = self.index
        qvec = idx.embed_query(query) if qvec is None else qvec
        # Vector candidates come from the configured store (ChromaDB by default)
        store_hits = idx.store.query(qvec, cfg.candidate_pool)
        sims = idx.all_similarities(qvec)
        vec_rank = {idx._by_id[cid]: r for r, (cid, _) in enumerate(store_hits) if cid in idx._by_id}
        bm = idx.bm25_scores(query)
        bm_order = [i for i in np.argsort(-np.array(bm)) if bm[i] > 0][: cfg.candidate_pool]
        bm_rank = {int(i): r for r, i in enumerate(bm_order)}

        candidates = set(vec_rank)
        if cfg.mode == "hybrid":
            candidates |= set(bm_rank)
        rows = []
        for i in candidates:
            fused = 0.0
            if i in vec_rank:
                fused += 1.0 / (RRF_K + vec_rank[i])
            if cfg.mode == "hybrid" and i in bm_rank:
                fused += 1.0 / (RRF_K + bm_rank[i])
            rows.append((i, fused, float(sims[i]), float(bm[i]), bm_rank.get(i)))
        rows.sort(key=lambda r: (-r[1], -r[2]))
        diag = {"candidates": len(rows), "vector_candidates": len(vec_rank), "bm25_candidates": len(bm_rank)}
        return rows, diag

    def search(self, query: str, cfg: RetrievalConfig) -> RetrievalResult:
        t0 = time.perf_counter()
        rows, diag = self._ranked(query, cfg)
        hits: list[Hit] = []
        per_doc: dict[str, int] = {}
        filtered = 0
        for i, fused, vs, bs, br in rows:
            strong_lexical = cfg.mode == "hybrid" and br is not None and br < 3
            if vs < cfg.min_score and not strong_lexical:
                filtered += 1
                continue
            chunk = self.index.chunks[i]
            if per_doc.get(chunk.source, 0) >= cfg.max_chunks_per_doc:
                continue
            per_doc[chunk.source] = per_doc.get(chunk.source, 0) + 1
            hits.append(Hit(chunk, len(hits) + 1, fused, vs, bs, br))
            if len(hits) >= cfg.top_k:
                break
        diag.update(
            {
                "mode": cfg.mode,
                "top_k": cfg.top_k,
                "min_score": cfg.min_score,
                "returned": len(hits),
                "filtered_below_threshold": filtered,
                "best_vector_score": round(max((h.vector_score for h in hits), default=0.0), 3),
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "backend": self.index.store.backend,
            }
        )
        return RetrievalResult(query=query, hits=hits, diagnostics=diag)

    def rank_of(self, query: str, chunk_ids: list[str], cfg: RetrievalConfig) -> dict[str, int | None]:
        """1-based position of each chunk in the unfiltered fused ranking (None if absent from candidates)."""
        deep = cfg.model_copy(update={"candidate_pool": max(cfg.candidate_pool, 60)})
        rows, _ = self._ranked(query, deep)
        pos = {self.index.chunks[i].chunk_id: r + 1 for r, (i, *_rest) in enumerate(rows)}
        return {cid: pos.get(cid) for cid in chunk_ids}

    def best_similarity(self, query: str) -> tuple[float, str | None]:
        qvec = self.index.embed_query(query)
        sims = self.index.all_similarities(qvec)
        if sims.size == 0:
            return 0.0, None
        i = int(np.argmax(sims))
        return float(sims[i]), self.index.chunks[i].chunk_id
