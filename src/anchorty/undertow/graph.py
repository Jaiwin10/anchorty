"""Undertow / Knowledge Intelligence Graph.

Turns the knowledge base into a claim graph so the factory can *see* where an agent will be pulled under:
  * claims      - (subject, attribute, value) triples with a verified verbatim quote. Text chunks are
                  extracted by the LLM (quote verified, otherwise dropped); CSV rows are converted deterministically.
  * entities    - subjects linked across documents (cross-document entities are where multi-hop questions live).
  * conflicts   - the same subject with different numbers ("22 days" / "24 days") or opposite rules ("must" /
                  "optional") in different passages; candidates are found deterministically, then adjudicated by
                  the LLM (contradiction vs different context).
  * distractors - near-duplicate passages (cosine >= 0.80) that carry different numbers: a classic cause of
                  confident wrong answers, because retrieval cannot tell them apart.
"""

from __future__ import annotations

import itertools
import re

import numpy as np
from pydantic import BaseModel, Field

from anchorty.llm import ChatMessage, LLMClient, StructuredOutputError, current_run
from anchorty.retrieval import KnowledgeIndex
from anchorty.utils.jsonx import stable_hash
from anchorty.utils.logging import get_logger
from anchorty.utils.parallel import parallel_map
from anchorty.utils.prompts import render_prompt
from anchorty.utils.text import normalize, numbers, quote_in_text, stems, truncate

log = get_logger("undertow.graph")

DISTRACTOR_SIM = 0.80
CHUNKS_PER_CALL = 6
MIN_PASSAGE_CHARS = 40
MAX_QUOTE_CHARS = 1000  # the prompt asks for 25 words; a longer sentence must not lose the "not" at its end
MAX_CANDIDATES = 48
CANDIDATES_PER_CALL = 8
MAX_POSTINGS = 400  # a word shared by more subjects than this says nothing about two of them being the same
_CODE_TOKEN = re.compile(r"[a-z]*\d[\w\-/]*", re.IGNORECASE)


# What a sentence does with its subject. Checked in this order: "not required" is optional, not required.
_MODALITY = [
    ("optional", re.compile(r"\b(optional|voluntary|need not|(?:not|no longer|never) (?:be )?(?:required|mandatory|necessary|needed|compulsory)|"
                            r"no [\w ]{1,40}(?:is |are )?(?:required|needed|necessary))\b", re.I)),
    ("forbidden", re.compile(r"\b(must not|may not|shall not|should not|cannot|can not|can't|mustn't|prohibited|forbidden|ineligible|excluded|never|"
                             r"(?:not|no longer) (?:be )?(?:allowed|permitted|eligible|entitled|covered|reimburs\w+|accepted|available))\b", re.I)),
    ("required", re.compile(r"\b(must|required|requires|mandatory|compulsory|obligatory|shall|has to|have to)\b", re.I)),
    ("allowed", re.compile(r"\b(may|can|allowed|permitted|eligible|entitled|covered|reimbursed|reimbursable|accepted)\b", re.I)),
]
_CLASHES = {frozenset(p) for p in (("required", "optional"), ("required", "forbidden"), ("required", "allowed"),
                                   ("optional", "forbidden"), ("allowed", "forbidden"))}


def modality(text: str) -> str | None:
    """Whether a rule requires, forbids, allows or leaves something optional; None for a plain statement."""
    return next((name for name, pat in _MODALITY if pat.search(text)), None)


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
    kind: str = "value"  # value: different numbers; rule: one text requires or allows what the other does not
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
    def key(self) -> str:
        """Identity that survives a rebuild, unlike `conflict_id`: the two quoted statements themselves."""
        return stable_hash(sorted([cl.source, normalize(cl.quote or cl.value)] for cl in self.claims))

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
            vals = "; ".join(f"'{statement(cl, c.kind)}' in {cl.source}" for cl in c.claims[:3])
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


def _topic(c: Claim) -> set[str]:
    return stems(f"{c.subject} {c.attribute}")


def _same_topic(a: Claim, b: Claim) -> bool:
    """Same thing, however the model split it: "shore staff" / "annual leave entitlement" is "annual leave" / "entitlement"."""
    ta, tb = _topic(a), _topic(b)
    shared_subject = stems(a.subject) & tb or stems(b.subject) & ta  # sharing only a generic attribute is not enough
    return bool(shared_subject) and min(len(ta), len(tb)) >= 2 and _overlap(ta, tb) >= 0.8


def _same_subject(a: Claim, b: Claim) -> bool:
    ka, kb = _subject_key(a.subject), _subject_key(b.subject)
    if any(ch.isdigit() for ch in ka) or any(ch.isdigit() for ch in kb):
        return ka == kb
    return _overlap(stems(a.subject), stems(b.subject)) >= 0.6 or _same_topic(a, b)


def statement(claim: Claim, kind: str) -> str:
    """How a claim reads in a conflict: its value, or for a rule the sentence, since "required" alone says too little."""
    return claim.quote if kind == "rule" and claim.quote else claim.value


def _names_an_id(column: str) -> bool:
    """`Part No`, `item_id`, `partNumber`, but not `Notes` or `Width`."""
    words = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", column).lower()
    return bool(re.search(r"(?<![a-z])(?:(?:part|item|article|order|ref|product)?(?:id|no|nr|number|code)|sku|part)(?![a-z])", words))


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
            ident = next((v for k, v in fields if any(c.isdigit() for c in v) and _names_an_id(k)), fields[0][1])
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


def _informative(text: str) -> int:
    """Conflicts and hallucinations live in numbers and rules, so those passages are read first."""
    return len(numbers(text)) + 2 * sum(bool(pat.search(text)) for _, pat in _MODALITY)


def extract_claims(index: KnowledgeIndex, client: LLMClient, per_chunk: int = 4, token_limit: int | None = None, workers: int = 1) -> tuple[list[Claim], dict]:
    """Read every passage, most informative first. `token_limit` caps the spend; the report says how much was read."""
    claims = _csv_claims(index)
    text_chunks = [c for c in index.chunks if c.kind != "csv" and len(c.text) >= MIN_PASSAGE_CHARS]
    text_chunks.sort(key=lambda c: -_informative(c.text))
    report = {"passages_total": len(text_chunks), "passages_analysed": 0, "csv_claims": len(claims), "llm_calls": 0, "dropped_unverified": 0, "failed_batches": 0}
    batches = [text_chunks[i : i + CHUNKS_PER_CALL] for i in range(0, len(text_chunks), CHUNKS_PER_CALL)]

    def read(batch: list) -> list[dict] | None:
        passages = "\n\n".join(f"[chunk_id: {c.chunk_id}] (source: {c.source})\n{truncate(c.text, 1700)}" for c in batch)
        prompt = render_prompt("undertow_claims_prompt", passages=passages, max_claims=per_chunk)
        try:
            out, _ = client.structured([ChatMessage(role="user", content=prompt)], _Items, "generator", max_tokens=2400)
        except StructuredOutputError as exc:
            log.warning("Claim extraction batch failed: %s", exc)
            return None
        return out.items

    ctx, step = current_run(), max(1, workers)
    start_tokens = ctx.tokens_used
    for i in range(0, len(batches), step):
        if token_limit is not None and ctx.tokens_used - start_tokens >= token_limit:
            break
        wave = batches[i : i + step]
        for batch, items in zip(wave, parallel_map(read, wave, workers), strict=True):
            report["llm_calls"] += 1
            if items is None:
                report["failed_batches"] += 1
                continue
            report["passages_analysed"] += len(batch)
            by_id = {c.chunk_id: c for c in batch}
            for it in items:
                ch = by_id.get(str(it.get("chunk_id", "")).strip())
                subject, attr, value, quote = (str(it.get(k, "")).strip() for k in ("subject", "attribute", "value", "quote"))
                if not ch or not subject or not value or not quote_in_text(quote, ch.text, threshold=0.85):
                    report["dropped_unverified"] += 1
                    continue
                claims.append(Claim(claim_id=f"c{len(claims)}", chunk_id=ch.chunk_id, source=ch.source, subject=subject, attribute=attr or "value",
                                    value=value, quote=quote[:MAX_QUOTE_CHARS], origin="llm"))
    report["llm_claims"] = sum(1 for c in claims if c.origin == "llm")
    return claims, report


def _pairs_about_one_subject(claims: list[Claim]) -> list[tuple[Claim, Claim]]:
    """Pairs whose subjects match, found through an index so thousands of table rows stay affordable."""
    postings: dict[str, list[int]] = {}
    for i, c in enumerate(claims):
        key = _subject_key(c.subject)
        for term in {key} if any(ch.isdigit() for ch in key) else _topic(c):
            postings.setdefault(term, []).append(i)
    pairs: set[tuple[int, int]] = set()
    for ids in postings.values():
        if len(ids) <= MAX_POSTINGS:
            pairs.update(itertools.combinations(ids, 2))
    return [(claims[i], claims[j]) for i, j in sorted(pairs) if _same_subject(claims[i], claims[j])]


def _clash(a: Claim, b: Claim) -> str | None:
    same_attribute = _overlap(stems(a.attribute), stems(b.attribute)) >= 0.5 or _same_topic(a, b)
    if same_attribute and a.nums and b.nums and not a.nums & b.nums:
        return "value"
    if a.origin == "csv" or b.origin == "csv":
        return None
    opposite = frozenset((modality(a.quote) or "", modality(b.quote) or "")) in _CLASHES
    if opposite and (same_attribute or _overlap(stems(a.quote), stems(b.quote)) >= 0.6):
        return "rule"
    return None


def find_conflict_candidates(claims: list[Claim]) -> list[Conflict]:
    """Every pair of passages that may disagree, once each, documents against each other before a document against itself."""
    candidates: list[Conflict] = []
    seen: set[str] = set()
    for a, b in _pairs_about_one_subject(claims):
        if a.chunk_id == b.chunk_id or (a.origin == "csv" and b.origin == "csv" and a.source == b.source):
            continue
        kind = _clash(a, b)
        if kind is None:
            continue
        # overlapping passages repeat sentences, so the same disagreement shows up several times
        sides = sorted([c.source, sorted(c.nums) if kind == "value" else modality(c.quote)] for c in (a, b))
        same = stable_hash([kind, sorted(_topic(a) & _topic(b)) if kind == "value" else _subject_key(a.subject), sides])
        if same in seen:
            continue
        seen.add(same)
        candidates.append(Conflict(conflict_id="", kind=kind, subject=a.subject, attribute=a.attribute, claims=[a, b], sources=[a.source, b.source]))
    candidates.sort(key=lambda c: c.sources[0] == c.sources[1])
    for i, c in enumerate(candidates):
        c.conflict_id = f"k{i}"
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
    passages = passages or {}
    for i in range(0, len(conflicts), CANDIDATES_PER_CALL):
        _adjudicate_batch(conflicts[i : i + CANDIDATES_PER_CALL], client, passages)


def _adjudicate_batch(conflicts: list[Conflict], client: LLMClient, passages: dict[str, str]) -> None:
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


def build_graph(index: KnowledgeIndex, client: LLMClient, token_limit: int | None = None, workers: int = 1) -> KnowledgeGraph:
    claims, report = extract_claims(index, client, token_limit=token_limit, workers=workers)
    entities: dict[str, dict] = {}
    for c in claims:
        e = entities.setdefault(_subject_key(c.subject), {"label": c.subject, "sources": [], "claim_ids": []})
        if c.source not in e["sources"]:
            e["sources"].append(c.source)
        e["claim_ids"].append(c.claim_id)
    found = find_conflict_candidates(claims)
    conflicts = found[:MAX_CANDIDATES]
    adjudicate(conflicts, client, {ch.chunk_id: ch.text for ch in index.chunks})
    g = KnowledgeGraph(claims=claims, entities=entities, conflicts=conflicts, distractors=find_distractors(index), extraction_report=report)
    g.stats = {
        "claims": len(claims),
        "entities": len(entities),
        "cross_document_entities": sum(1 for e in entities.values() if len(e["sources"]) >= 2),
        "conflict_candidates": len(conflicts),
        "candidates_not_checked": len(found) - len(conflicts),
        "passages_analysed": report["passages_analysed"],
        "passages_total": report["passages_total"],
        "confirmed_contradictions": len(g.confirmed_conflicts()),
        "distractor_pairs": len(g.distractors),
        "sources": sorted({c.source for c in claims}),
    }
    return g
