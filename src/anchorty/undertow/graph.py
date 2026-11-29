"""Undertow / Knowledge Intelligence Graph.

Turns the knowledge base into a claim graph so the factory can *see* where an agent will be pulled under:
  * claims      - (subject, attribute, value) triples with a verified verbatim quote. Text chunks are
                  extracted by the LLM (quote verified, otherwise dropped); CSV rows are converted deterministically.
  * entities    - subjects linked across documents (cross-document entities are where multi-hop questions live).
  * conflicts   - same subject+attribute with different numeric values in different passages; candidates are
                  found deterministically, then adjudicated by the LLM (contradiction vs different context).
  * distractors - near-duplicate passages (cosine >= 0.80) that carry different numbers: a classic cause of
                  confident wrong answers, because retrieval cannot tell them apart.
"""

from __future__ import annotations

import itertools
import re

import numpy as np
from pydantic import BaseModel, Field

from anchorty.llm import ChatMessage, LLMClient, StructuredOutputError
from anchorty.retrieval import KnowledgeIndex
from anchorty.utils.logging import get_logger
from anchorty.utils.prompts import render_prompt
from anchorty.utils.text import normalize, numbers, quote_in_text, stems, truncate

log = get_logger("undertow.graph")

DISTRACTOR_SIM = 0.80
CHUNKS_PER_CALL = 6
_CODE_TOKEN = re.compile(r"[a-z]*\d[\w\-/]*", re.IGNORECASE)


class Claim(BaseModel):
    claim_id: str
    chunk_id: str
    source: str
    subject: str
    attribute: str
    value: str
    quote: str = ""
    origin: str = "llm"

    @property
    def nums(self) -> set[str]:
        return numbers(self.value)


CONFIRMED_VERDICTS = ("contradiction", "superseded")
# A scope that is only a date or version is not a different situation: it is the same rule at another point in time.
_TEMPORAL = re.compile(r"\b(?:19|20)\d{2}\b|\beffective\b|\bversion\b|\brev(?:ision|ised)?\b|\bv\d", re.I)


class Conflict(BaseModel):
    conflict_id: str
    subject: str
    attribute: str
    claims: list[Claim]
    sources: list[str]
    verdict: str = "candidate"
    explanation: str = ""
    user_question: str = ""
    scope_quotes: dict[str, str] = Field(default_factory=dict)
    downgraded: bool = False
    newer_claim_id: str = ""  # for 'superseded': the claim the documents mark as current

    @property
    def newer_source(self) -> str:
        return next((cl.source for cl in self.claims if cl.claim_id == self.newer_claim_id), "")


class DistractorPair(BaseModel):
    chunk_a: str
    chunk_b: str
    source_a: str
    source_b: str
    similarity: float
    numbers_only_in_a: list[str] = Field(default_factory=list)
    numbers_only_in_b: list[str] = Field(default_factory=list)


class KnowledgeGraph(BaseModel):
    claims: list[Claim] = Field(default_factory=list)
    entities: dict[str, dict] = Field(default_factory=dict)
    conflicts: list[Conflict] = Field(default_factory=list)
    distractors: list[DistractorPair] = Field(default_factory=list)
    stats: dict = Field(default_factory=dict)
    extraction_report: dict = Field(default_factory=dict)

    def confirmed_conflicts(self) -> list[Conflict]:
        """Conflicts the agent must be warned about: plain contradictions, and version drift ('superseded'), where an
        older value is still in circulation and will mislead anyone who retrieves it."""
        return [c for c in self.conflicts if c.verdict in CONFIRMED_VERDICTS]

    def claims_by_chunk(self) -> dict[str, list[Claim]]:
        out: dict[str, list[Claim]] = {}
        for c in self.claims:
            out.setdefault(c.chunk_id, []).append(c)
        return out

    def conflict_chunks(self, confirmed_only: bool = True) -> set[str]:
        pool = self.confirmed_conflicts() if confirmed_only else self.conflicts
        return {cl.chunk_id for c in pool for cl in c.claims}

    def distractor_chunks(self) -> set[str]:
        return {x for d in self.distractors for x in (d.chunk_a, d.chunk_b)}

    def risk_summary(self) -> str:
        lines = []
        for c in self.confirmed_conflicts()[:5]:
            vals = "; ".join(f"'{cl.value}' in {cl.source}" for cl in c.claims[:3])
            kind = f"SUPERSEDED (current: {c.newer_source or 'unclear'})" if c.verdict == "superseded" else "CONTRADICTION"
            lines.append(f"- {kind} on {c.subject} / {c.attribute}: {vals}")
        if self.distractors:
            lines.append(f"- {len(self.distractors)} near-duplicate passage pair(s) with different numbers (retrieval may confuse them)")
        return "\n".join(lines)

    def to_dot(self, max_entities: int = 24) -> str:
        """Graphviz DOT: documents, cross-document entities, conflicts (red) and distractors (dashed)."""

        def esc(s: str) -> str:
            return s.replace('"', "'")

        sources = sorted({c.source for c in self.claims})
        ents = sorted(((k, v) for k, v in self.entities.items() if len(v["sources"]) >= 2), key=lambda kv: -len(kv[1]["claim_ids"]))[:max_entities]
        out = [
            "graph G {",
            'graph [bgcolor="transparent", rankdir=LR, fontname="Helvetica", pad=0.3];',
            'node [fontname="Helvetica", fontsize=10, color="#5b6660", fontcolor="#1f2623"];',
            'edge [color="#9aa59f"];',
        ]
        for s in sources:
            out.append(f'"doc:{esc(s)}" [label="{esc(s)}", shape=box, style="rounded,filled", fillcolor="#e7efe9", color="#1f5c46"];')
        for key, v in ents:
            out.append(f'"ent:{esc(key)}" [label="{esc(truncate(v["label"], 28))}", shape=ellipse];')
            for s in v["sources"]:
                out.append(f'"ent:{esc(key)}" -- "doc:{esc(s)}";')
        for c in self.confirmed_conflicts():
            for a, b in itertools.combinations(sorted(set(c.sources)), 2):
                out.append(
                    f'"doc:{esc(a)}" -- "doc:{esc(b)}" [color="#b3412e", penwidth=2, label="conflict: {esc(truncate(c.attribute, 22))}", fontcolor="#b3412e", fontsize=9];'
                )
        seen = set()
        for d in self.distractors[:8]:
            pair = tuple(sorted((d.source_a, d.source_b)))
            if pair in seen or pair[0] == pair[1]:
                continue
            seen.add(pair)
            out.append(f'"doc:{esc(pair[0])}" -- "doc:{esc(pair[1])}" [style=dashed, color="#b7862a", label="look-alike passages", fontcolor="#b7862a", fontsize=9];')
        out.append("}")
        return "\n".join(out)


class _Items(BaseModel):
    items: list[dict] = Field(default_factory=list)


def _subject_key(subject: str) -> str:
    codes = [t for t in _CODE_TOKEN.findall(normalize(subject)) if any(ch.isdigit() for ch in t)]
    if codes:
        return codes[0]
    st = sorted(stems(subject))
    return " ".join(st[:4]) if st else normalize(subject)[:30]


def _overlap(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


def _same_subject(a: Claim, b: Claim) -> bool:
    ka, kb = _subject_key(a.subject), _subject_key(b.subject)
    if any(ch.isdigit() for ch in ka) or any(ch.isdigit() for ch in kb):
        return ka == kb
    return _overlap(stems(a.subject), stems(b.subject)) >= 0.6


def _csv_claims(index: KnowledgeIndex) -> list[Claim]:
    claims: list[Claim] = []
    for ch in index.chunks:
        if ch.kind != "csv":
            continue
        for line in ch.text.splitlines():
            body = line.split(" - ", 1)[1] if " - " in line else line
            fields = [f.split(":", 1) for f in body.split("; ") if ":" in f]
            fields = [(k.strip(), v.strip()) for k, v in fields if v.strip()]
            if len(fields) < 2:
                continue
            ident = next((v for k, v in fields if any(c.isdigit() for c in v) and re.search(r"(id|no|number|code|sku|part)", k, re.I)), fields[0][1])
            name = next((v for k, v in fields if re.search(r"(name|description|item)", k, re.I)), "")
            subject = f"{ident} {name}".strip()
            for k, v in fields:
                if v == ident:
                    continue
                claims.append(
                    Claim(claim_id=f"c{len(claims)}", chunk_id=ch.chunk_id, source=ch.source, subject=subject, attribute=k, value=v,
                          quote=f"{k}: {v}", origin="csv")
                )
    return claims


def extract_claims(index: KnowledgeIndex, client: LLMClient, max_text_chunks: int = 36, per_chunk: int = 4) -> tuple[list[Claim], dict]:
    claims = _csv_claims(index)
    text_chunks = [c for c in index.chunks if c.kind != "csv" and len(c.text) > 120]
    if len(text_chunks) > max_text_chunks:
        # prefer chunks dense in numbers/values: that is where conflicts and hallucinations live
        text_chunks = sorted(text_chunks, key=lambda c: -len(numbers(c.text)))[:max_text_chunks]
    by_id = {c.chunk_id: c for c in text_chunks}
    report = {"text_chunks_analysed": len(text_chunks), "csv_claims": len(claims), "llm_calls": 0, "dropped_unverified": 0, "failed_batches": 0}
    for i in range(0, len(text_chunks), CHUNKS_PER_CALL):
        batch = text_chunks[i : i + CHUNKS_PER_CALL]
        passages = "\n\n".join(f"[chunk_id: {c.chunk_id}] (source: {c.source})\n{truncate(c.text, 900)}" for c in batch)
        report["llm_calls"] += 1
        try:
            out, _ = client.structured(
                [ChatMessage(role="user", content=render_prompt("undertow_claims_prompt", passages=passages, max_claims=per_chunk))],
                _Items, "generator", max_tokens=2400,
            )
        except StructuredOutputError as exc:
            report["failed_batches"] += 1
            log.warning("Claim extraction batch failed: %s", exc)
            continue
        for it in out.items:
            ch = by_id.get(str(it.get("chunk_id", "")).strip())
            subject, attr, value, quote = (str(it.get(k, "")).strip() for k in ("subject", "attribute", "value", "quote"))
            if not ch or not subject or not value or not quote_in_text(quote, ch.text, threshold=0.85):
                report["dropped_unverified"] += 1
                continue
            claims.append(Claim(claim_id=f"c{len(claims)}", chunk_id=ch.chunk_id, source=ch.source, subject=subject, attribute=attr or "value",
                                value=value, quote=quote[:300], origin="llm"))
    report["llm_claims"] = sum(1 for c in claims if c.origin == "llm")
    return claims, report


def find_conflict_candidates(claims: list[Claim], limit: int = 12) -> list[Conflict]:
    candidates: list[Conflict] = []
    for a, b in itertools.combinations(claims, 2):
        if a.chunk_id == b.chunk_id or (a.origin == "csv" and b.origin == "csv" and a.source == b.source):
            continue
        if not _same_subject(a, b) or _overlap(stems(a.attribute), stems(b.attribute)) < 0.5:
            continue
        na, nb = a.nums, b.nums
        if not na or not nb or na & nb:
            continue  # only clear numeric disagreements are flagged deterministically
        candidates.append(Conflict(conflict_id=f"k{len(candidates)}", subject=a.subject, attribute=a.attribute, claims=[a, b], sources=[a.source, b.source]))
        if len(candidates) >= limit:
            break
    return candidates


def _scope_is_proven(c: Conflict, passages: dict[str, str]) -> bool:
    """A 'different_context' verdict stands only if every side's scope is quoted verbatim from its own passage
    and the scopes actually differ. Otherwise the model inferred a context the documents never state."""
    scopes = []
    for cl in c.claims:
        q = (c.scope_quotes.get(cl.claim_id) or "").strip()
        if len(q.split()) < 2 or not quote_in_text(q, passages.get(cl.chunk_id, cl.quote)):
            return False
        scopes.append(stems(normalize(q)))
    # "all shore staff" vs "Shore staff" is one group: scopes differ only if neither contains the other
    return all(not (a <= b or b <= a) for a, b in itertools.combinations(scopes, 2))


def adjudicate(conflicts: list[Conflict], client: LLMClient, passages: dict[str, str] | None = None) -> None:
    """Classify numeric disagreements. The costs are asymmetric: a false 'contradiction' only makes the agent cite
    both sources, while a false 'different_context' hides a real conflict. So 'different_context' must be proven
    with verbatim scope quotes and is otherwise downgraded to 'contradiction'."""
    if not conflicts:
        return
    passages = passages or {}
    block = "\n\n".join(
        f"CANDIDATE {c.conflict_id}: subject '{c.subject}', attribute '{c.attribute}'\n" + "\n".join(
            f"  - claim {cl.claim_id} ({cl.source}): \"{cl.quote}\"\n    full passage: \"{truncate(passages.get(cl.chunk_id, cl.quote), 900)}\""
            for cl in c.claims)
        for c in conflicts
    )
    try:
        out, _ = client.structured([ChatMessage(role="user", content=render_prompt("undertow_conflict_prompt", candidates=block))], _Items, "judge", max_tokens=1800)
    except StructuredOutputError as exc:
        log.warning("Conflict adjudication failed; candidates stay unconfirmed: %s", exc)
        return
    by_id = {c.conflict_id: c for c in conflicts}
    for it in out.items:
        c = by_id.get(str(it.get("candidate_id", "")).strip())
        if c:
            verdict = str(it.get("verdict", "candidate"))
            c.verdict = verdict if verdict in ("contradiction", "superseded", "different_context", "same_value") else "candidate"
            c.explanation = str(it.get("explanation", ""))[:300]
            c.user_question = str(it.get("user_question", ""))[:300]
            raw = it.get("scope_quotes")
            c.scope_quotes = {str(k): str(v)[:200] for k, v in raw.items()} if isinstance(raw, dict) else {}
            newer = str(it.get("newer_claim_id", "")).strip()
            c.newer_claim_id = newer if newer in {cl.claim_id for cl in c.claims} else ""
            if c.verdict == "different_context" and not _scope_is_proven(c, passages):
                c.verdict, c.downgraded = "contradiction", True
                c.explanation = "[Downgraded from 'different_context': the documents do not state distinct scopes verbatim.] " + c.explanation
            elif c.verdict == "different_context" and any(_TEMPORAL.search(q) for q in c.scope_quotes.values()):
                c.verdict, c.downgraded = "superseded", True
                c.explanation = "[Reclassified from 'different_context': the scopes differ only by date or version.] " + c.explanation


def find_distractors(index: KnowledgeIndex, limit: int = 15) -> list[DistractorPair]:
    emb = index.embeddings
    if len(index.chunks) < 2:
        return []
    sims = emb @ emb.T
    np.fill_diagonal(sims, 0)
    pairs = np.argwhere(np.triu(sims) >= DISTRACTOR_SIM)
    out: list[DistractorPair] = []
    for i, j in sorted(pairs.tolist(), key=lambda p: -sims[p[0], p[1]]):
        a, b = index.chunks[i], index.chunks[j]
        na, nb = numbers(a.text), numbers(b.text)
        if not na or not nb or na == nb:
            continue
        out.append(
            DistractorPair(chunk_a=a.chunk_id, chunk_b=b.chunk_id, source_a=a.source, source_b=b.source, similarity=round(float(sims[i, j]), 3),
                           numbers_only_in_a=sorted(na - nb)[:6], numbers_only_in_b=sorted(nb - na)[:6])
        )
        if len(out) >= limit:
            break
    return out


def build_graph(index: KnowledgeIndex, client: LLMClient, max_text_chunks: int = 36) -> KnowledgeGraph:
    claims, report = extract_claims(index, client, max_text_chunks)
    entities: dict[str, dict] = {}
    for c in claims:
        e = entities.setdefault(_subject_key(c.subject), {"label": c.subject, "sources": [], "claim_ids": []})
        if c.source not in e["sources"]:
            e["sources"].append(c.source)
        e["claim_ids"].append(c.claim_id)
    conflicts = find_conflict_candidates(claims)
    adjudicate(conflicts, client, {ch.chunk_id: ch.text for ch in index.chunks})
    g = KnowledgeGraph(claims=claims, entities=entities, conflicts=conflicts, distractors=find_distractors(index), extraction_report=report)
    g.stats = {
        "claims": len(claims),
        "entities": len(entities),
        "cross_document_entities": sum(1 for e in entities.values() if len(e["sources"]) >= 2),
        "conflict_candidates": len(conflicts),
        "confirmed_contradictions": len(g.confirmed_conflicts()),
        "distractor_pairs": len(g.distractors),
        "sources": sorted({c.source for c in claims}),
    }
    return g
