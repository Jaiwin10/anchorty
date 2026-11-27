"""Module 2 - Groundability guard.

For every requested topic: retrieve evidence (hybrid search), let the LLM classify support with verbatim
quotes, then VERIFY deterministically. A "supported" verdict without a verified verbatim quote is downgraded,
so the auditor cannot talk the factory into building an agent that will hallucinate a gap away.
Unsupported topics become explicit refusal boundaries in the generated agent.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from valverde.llm import ChatMessage, LLMClient
from valverde.retrieval import Retriever
from valverde.schemas.agent import RetrievalConfig
from valverde.schemas.requirements import Evidence, GroundingReport, Requirements, TopicCoverage
from valverde.utils.prompts import render_prompt
from valverde.utils.text import normalize, quote_in_text, truncate

EVIDENCE_PER_TOPIC = 4
TOPICS_PER_CALL = 4
# Below this cosine similarity, no passage is plausibly about the topic; an LLM "supported" is overruled.
NO_SIGNAL_SIMILARITY = 0.22


class _TopicVerdict(BaseModel):
    topic: str
    status: str = "unsupported"
    evidence: list[dict] = Field(default_factory=list)
    rationale: str = ""
    missing_information: str = ""
    recommendation: str = ""


class _Verdicts(BaseModel):
    topics: list[_TopicVerdict]


class GroundabilityGuard:
    def __init__(self, client: LLMClient, retriever: Retriever):
        self.client = client
        self.retriever = retriever
        self.cfg = RetrievalConfig(top_k=EVIDENCE_PER_TOPIC, mode="hybrid", min_score=0.0, max_chunks_per_doc=3)

    def assess(self, req: Requirements) -> GroundingReport:
        topics: list[tuple[str, str]] = [(t, "must_answer") for t in req.must_answer_topics]
        for extra in req.unsupported_requirements:
            if normalize(extra) not in {normalize(t) for t, _ in topics}:
                topics.append((extra, "capability"))
        retrieved = {t: self.retriever.search(t, self.cfg) for t, _ in topics}

        verdicts: dict[str, _TopicVerdict] = {}
        for i in range(0, len(topics), TOPICS_PER_CALL):
            batch = topics[i : i + TOPICS_PER_CALL]
            blocks = []
            for t, _ in batch:
                res = retrieved[t]
                ev = "\n".join(f"  [{h.chunk.chunk_id}] ({h.chunk.source}) {truncate(h.chunk.text, 650)}" for h in res.hits) or "  (nothing retrieved)"
                blocks.append(f"TOPIC: {t}\n{ev}")
            prompt = render_prompt("grounding_prompt", topics_block="\n\n".join(blocks))
            out, _ = self.client.structured([ChatMessage(role="user", content=prompt)], _Verdicts, "generator", max_tokens=2200)
            for v in out.topics:
                verdicts[normalize(v.topic)] = v

        coverage: list[TopicCoverage] = []
        for t, kind in topics:
            res = retrieved[t]
            hit_by_id = {h.chunk.chunk_id: h for h in res.hits}
            v = verdicts.get(normalize(t))
            llm_status = v.status if v and v.status in ("supported", "partial", "unsupported") else "unsupported"
            evidence: list[Evidence] = []
            for e in (v.evidence if v else [])[:3]:
                cid = str(e.get("chunk_id", ""))
                quote = str(e.get("quote", ""))[:400]
                hit = hit_by_id.get(cid)
                chunk = hit.chunk if hit else self.retriever.index.chunk(cid)
                verified = bool(chunk and quote and quote_in_text(quote, chunk.text))
                evidence.append(
                    Evidence(
                        source=chunk.source if chunk else "unknown", chunk_id=cid, quote=quote,
                        score=round(hit.vector_score, 3) if hit else 0.0, verified=verified,
                    )
                )
            best_sim = max((h.vector_score for h in res.hits), default=0.0)
            status = llm_status
            downgraded = False
            verified_any = any(e.verified for e in evidence)
            if status == "supported" and not verified_any:
                status, downgraded = ("partial" if best_sim >= 0.35 else "unsupported"), True
            elif status in ("supported", "partial") and best_sim < NO_SIGNAL_SIMILARITY and not verified_any or status == "partial" and not verified_any:
                status, downgraded = "unsupported", True
            rationale = v.rationale if v else "No verdict returned by the auditor; treated as unsupported."
            if downgraded:
                rationale += f" [Downgraded from '{llm_status}': no verbatim evidence could be verified (best similarity {best_sim:.2f}).]"
            coverage.append(
                TopicCoverage(
                    topic=t, kind=kind, status=status, llm_status=llm_status, evidence=evidence, rationale=rationale.strip(),
                    missing_information=(v.missing_information if v else ""), recommendation=(v.recommendation if v else ""),
                    downgraded=downgraded,
                )
            )
        supported = [c.topic for c in coverage if c.status == "supported"]
        partial = [c.topic for c in coverage if c.status == "partial"]
        unsupported = [c.topic for c in coverage if c.status == "unsupported"]
        recs = [f"{c.topic}: {c.recommendation}" for c in coverage if c.status != "supported" and c.recommendation]
        must = [c for c in coverage if c.kind == "must_answer"]
        ratio = (sum(1.0 if c.status == "supported" else 0.5 if c.status == "partial" else 0.0 for c in must) / len(must)) if must else 0.0
        boundaries = unsupported + [
            f"{c.topic} (not covered: {c.missing_information or 'details beyond what is documented'})" for c in coverage if c.status == "partial"
        ]
        summary = (
            f"{len(supported)} supported, {len(partial)} partial, {len(unsupported)} unsupported of {len(coverage)} topics. "
            + (f"Gaps become refusal boundaries: {', '.join(unsupported)}." if unsupported else "No unsupported topics.")
        )
        return GroundingReport(
            topics=coverage,
            supported=supported,
            partial=partial,
            unsupported=unsupported,
            recommended_documents=recs,
            refusal_boundaries_added=boundaries,
            summary=summary,
            coverage_ratio=round(ratio, 3),
        )
