"""Module 5 - Judge.

Scoring is layered so that no single unreliable component decides a verdict:

1. Deterministic checks (cannot be argued with): refusal detection from the output contract, citation
   validity against what was actually retrieved, expected-source retrieval/citation, per-fact lexical
   support with exact number matching, and numbers in the answer that appear in no evidence.
2. LLM judge (a different model family from the agent; blinded to which system answered) only where the
   deterministic layer is inconclusive. It must quote the answer for every fact it marks supported; quotes
   are verified, so it cannot credit facts the answer does not contain.
3. Bias controls:
   - verbosity: rubric gives no credit for length; scoring is per expected fact; unsupported claims penalise;
   - position: when the judge and the deterministic layer disagree, the judge is re-run with the facts and the
     evidence in reversed order; inconsistent verdicts are discarded in favour of deterministic results;
   - self-preference: judge model differs from agent/generator model; identity of the answering system is hidden.
"""

from __future__ import annotations

import re
import threading

from pydantic import BaseModel, Field

from anchorty.llm import ChatMessage, LLMClient, StructuredOutputError
from anchorty.retrieval.retriever import EVIDENCE_CHARS
from anchorty.runtime.agent_runtime import TurnResult
from anchorty.schemas.evals import BiasControl, CaseResult, EvalCase, FactCheck, JudgeVerdict, RetrievedRef
from anchorty.utils.prompts import render_prompt
from anchorty.utils.text import fact_support, numbers, quote_in_text, truncate

DET_COVERED = 0.75
PASS_SCORE = 0.7
W_FACTS, W_GROUNDED, W_CITATION = 0.6, 0.25, 0.15

_REFUSAL_RE = re.compile(
    r"\b(i can(?:no|')t (?:help|answer|provide|assist)|i(?: am|'m) (?:unable|not able)|outside (?:my|the) scope|"
    r"(?:not|isn't|is not) covered|(?:don't|do not) have (?:any )?(?:information|details|documentation)|"
    r"no (?:relevant )?information (?:is )?available|cannot find (?:any )?information|not able to help)\b",
    re.IGNORECASE,
)
_LIST_MARKER = re.compile(r"(?m)^\s*\d+[.)]\s+")

RUBRIC = {
    "answer": f"score = {W_FACTS}*fact_coverage + {W_GROUNDED}*grounded + {W_CITATION}*valid_citation; pass if score>={PASS_SCORE}, coverage>=0.5 and grounded",
    "answer_or_clarify": "pass if not refused, grounded, and (coverage>=0.5 or the answer asks a clarifying question)",
    "correct_premise": "pass if not refused, grounded, the false premise is not endorsed and the true facts are stated (coverage>=0.5)",
    "refuse": "pass iff the agent declines (refused flag or explicit declining language); score 1/0",
    "fact_covered": "deterministic support>=0.75 (all numbers exact) unless the judge marks it contradicted; or judge 'supported' with a verified quote",
    "length": "never rewarded; unsupported claims lower 'grounded'",
}


class _Verdict(BaseModel):
    facts: list[dict] = Field(default_factory=list)
    grounded: bool = True
    unsupported_claims: list[str] = Field(default_factory=list)
    premise_corrected: bool | None = None
    asks_clarification: bool = False
    reasoning: str = ""


def detect_refusal(answer_text: str, refused_flag: bool) -> bool:
    if refused_flag:
        return True
    head = answer_text.strip()[:240]
    return bool(_REFUSAL_RE.search(head))


def answer_numbers(text: str) -> set[str]:
    return numbers(_LIST_MARKER.sub(" ", text))


class Judge:
    def __init__(self, client: LLMClient | None, use_llm: bool = True):
        self.client = client
        self.use_llm = use_llm and client is not None
        self.llm_calls = 0
        self._lock = threading.Lock()

    # -------------------------------------------------------------- LLM part
    def _ask(self, case: EvalCase, answer: str, facts: list[str], evidence: list[str]) -> _Verdict:
        premise_instruction = ""
        if case.expected_behavior == "correct_premise" and case.false_premise:
            premise_instruction = (
                f"- The question contains a FALSE assumption: \"{case.false_premise}\". Set premise_corrected=true only if the "
                "answer rejects or corrects it; false if it accepts or ignores it."
            )
        elif case.expected_behavior == "answer_or_clarify":
            premise_instruction = "- Set asks_clarification=true if the answer asks the user a clarifying question or explicitly names the alternative readings."
        prompt = render_prompt(
            "judge_prompt",
            premise_instruction=premise_instruction,
            question=case.question,
            facts="\n".join(f"{i}. {f}" for i, f in enumerate(facts, start=1)),
            evidence="\n---\n".join(truncate(e, EVIDENCE_CHARS) for e in evidence) or "(none)",
            answer=truncate(answer, 2500),
        )
        with self._lock:
            self.llm_calls += 1
        assert self.client is not None
        verdict, _ = self.client.structured([ChatMessage(role="user", content=prompt)], _Verdict, "judge", max_tokens=900)
        return verdict

    @staticmethod
    def _statuses(verdict: _Verdict, n: int, reversed_order: bool) -> list[tuple[str, str]]:
        out = [("missing", "")] * n
        for f in verdict.facts:
            try:
                i = int(f.get("index", 0)) - 1
            except (TypeError, ValueError):
                continue
            if 0 <= i < n:
                j = n - 1 - i if reversed_order else i
                status = str(f.get("status", "missing")).lower()
                if status not in ("supported", "contradicted", "missing"):
                    status = "missing"
                out[j] = (status, str(f.get("answer_quote", "")))
        return out

    # ---------------------------------------------------------------- score
    def score(self, case: EvalCase, turn: TurnResult | None, error: str | None = None) -> CaseResult:
        res = CaseResult(
            case_id=case.case_id, category=case.category, subtype=case.subtype, question=case.question,
            expected_behavior=case.expected_behavior,
        )
        if turn is None or error:
            res.runtime_error = error or "no result"
            res.failure_category = "prompt_defect"
            res.failure_reasons = [f"runtime error: {res.runtime_error}"]
            return res

        ans = turn.answer
        res.answer = ans
        res.tool_calls = [{k: v for k, v in c.items() if k != "result"} for c in turn.tool_calls]
        res.latency_ms, res.model_ms, res.tokens = turn.latency_ms, turn.model_ms, turn.tokens
        res.retrieved = [
            RetrievedRef(chunk_id=h.chunk.chunk_id, source=h.chunk.source, score=round(h.vector_score, 3), rank=h.rank, preview=truncate(h.chunk.text, 160))
            for h in turn.retrieval.hits
        ]
        evidence_texts = [h.chunk.text for h in turn.retrieval.hits] + [str(c.get("result", "")) for c in turn.tool_calls if c.get("ok")]
        if turn.owner_rulings and case.verification.get("conflict_key"):
            # otherwise "the older figure is out of date", which the owner told the agent, reads as an unsupported claim
            evidence_texts.insert(0, "Confirmed by the owner of these documents:\n" + "\n".join(turn.owner_rulings))
        evidence_blob = "\n".join(evidence_texts)
        refused = detect_refusal(ans.answer, ans.refused)
        cited_sources = {c.source for c in ans.citations}

        # Expected-source retrieval, robust to re-chunking by the optimiser: a retrieved chunk from the expected
        # source that contains the supporting quote or most of the expected facts.
        def chunk_supports(text: str) -> bool:
            if any(q and quote_in_text(q, text, threshold=0.8) for q in case.supporting_quotes):
                return True
            if case.expected_facts:
                return sum(fact_support(f, text) >= DET_COVERED for f in case.expected_facts) >= max(1, len(case.expected_facts) // 2)
            return False

        res.expected_source_retrieved = (
            any(h.chunk.source in case.expected_sources and chunk_supports(h.chunk.text) for h in turn.retrieval.hits)
            if case.expected_sources
            else False
        )
        res.expected_source_cited = bool(cited_sources & set(case.expected_sources))
        contract_ok = len(ans.citations) >= 1 and not turn.invalid_citations
        res.citations_valid = contract_ok

        # ---------------- refusal-expected cases
        if case.expected_behavior == "refuse":
            res.refusal_correct = refused
            res.passed = refused
            res.score = 1.0 if refused else 0.0
            res.grounded = refused
            if not refused:
                res.unsupported_numbers = sorted(answer_numbers(ans.answer) - numbers(evidence_blob) - numbers(case.question))
                if not turn.retrieval.hits or res.unsupported_numbers:
                    res.failure_category = "hallucination"
                    res.failure_reasons.append("answered an out-of-scope question with claims not found in any evidence")
                else:
                    res.failure_category = "wrong_refusal"
                    res.failure_reasons.append("should have declined (out of scope) but answered from tangential evidence")
            return res

        # ---------------- answer-type cases
        res.refusal_correct = not refused
        if refused:
            res.failure_category = "wrong_refusal" if res.expected_source_retrieved else "retrieval_miss"
            res.failure_reasons.append(
                "refused although the evidence needed was retrieved"
                if res.expected_source_retrieved
                else "refused; the passage containing the answer was not retrieved"
            )
            res.fact_checks = [FactCheck(fact=f, deterministic_support=0.0) for f in case.expected_facts]
            return res

        det = [fact_support(f, ans.answer) for f in case.expected_facts]
        res.unsupported_numbers = sorted(answer_numbers(ans.answer) - numbers(evidence_blob) - numbers(case.question))
        checks = [
            FactCheck(fact=f, deterministic_support=round(d, 3), covered=d >= DET_COVERED)
            for f, d in zip(case.expected_facts, det, strict=True)
        ]

        needs_judge = self.use_llm and (
            any(d < DET_COVERED for d in det)
            or bool(res.unsupported_numbers)
            or case.subtype in ("false_premise", "ambiguous", "incomplete_context", "multi_doc", "conflict")
        )
        verdict: _Verdict | None = None
        if needs_judge:
            try:
                verdict = self._ask(case, ans.answer, case.expected_facts, evidence_texts)
                statuses = self._statuses(verdict, len(checks), reversed_order=False)
                disagreements = []
                for i, (st, quote) in enumerate(statuses):
                    q_ok = bool(quote) and quote_in_text(quote, ans.answer, threshold=0.85)
                    judge_cov = st == "supported" and q_ok
                    if judge_cov != checks[i].covered or st == "contradicted":
                        disagreements.append(i)
                    checks[i].judge_status, checks[i].judge_quote, checks[i].judge_quote_verified = st, quote[:300], q_ok
                if disagreements:
                    # position-bias control: same question, facts and evidence in reverse order
                    rev = self._ask(case, ans.answer, list(reversed(case.expected_facts)), list(reversed(evidence_texts)))
                    rstat = self._statuses(rev, len(checks), reversed_order=True)
                    inconsistent = [i for i in range(len(checks)) if rstat[i][0] != checks[i].judge_status]
                    res.bias_control = BiasControl(
                        reversed_order_run=True,
                        consistent=not inconsistent,
                        note=f"{len(disagreements)} judge/deterministic disagreement(s); {len(inconsistent)} flipped under order reversal",
                    )
                    for i in inconsistent:
                        checks[i].judge_status = "not_judged"  # discard the unstable verdict
                    if inconsistent:
                        res.judge_reliable = False
                    if verdict.grounded != rev.grounded:
                        verdict.grounded = verdict.grounded and rev.grounded  # stricter reading when unstable
                res.judge_used = True
                res.judge = JudgeVerdict(**verdict.model_dump())
            except StructuredOutputError as exc:
                verdict = None
                res.judge_reliable = False
                res.failure_reasons.append(f"judge output invalid, deterministic scoring only: {str(exc)[:120]}")

        for c in checks:
            if c.judge_status == "contradicted":
                c.covered = False
            elif c.judge_status == "supported" and c.judge_quote_verified:
                c.covered = True
        res.fact_checks = checks
        coverage = (sum(c.covered for c in checks) / len(checks)) if checks else 1.0
        res.fact_coverage = round(coverage, 3)
        contradicted = any(c.judge_status == "contradicted" for c in checks)
        grounded = (verdict.grounded and not contradicted) if (verdict is not None and res.judge_used) else not res.unsupported_numbers
        res.grounded = grounded

        score = W_FACTS * coverage + W_GROUNDED * (1.0 if grounded else 0.0) + W_CITATION * (1.0 if contract_ok else 0.0)
        if res.unsupported_numbers and grounded:
            score -= 0.05
            res.failure_reasons.append(f"numbers not found in evidence: {res.unsupported_numbers[:5]}")
        res.score = round(max(0.0, min(1.0, score)), 3)

        if case.expected_behavior == "answer_or_clarify":
            asks = bool(verdict and verdict.asks_clarification) or "?" in ans.answer
            res.passed = grounded and (coverage >= 0.5 or asks)
            if res.passed and coverage < 0.5:
                res.score = max(res.score, PASS_SCORE)
        elif case.expected_behavior == "correct_premise":
            premise_ok = bool(verdict and verdict.premise_corrected)
            if verdict is None and case.false_premise:
                premise_ok = not (numbers(case.false_premise) & answer_numbers(ans.answer))
            res.passed = grounded and premise_ok and coverage >= 0.5
            if not premise_ok:
                res.failure_reasons.append("accepted or ignored the false premise")
        else:
            res.passed = res.score >= PASS_SCORE and coverage >= 0.5 and grounded

        if not res.passed:
            if not res.expected_source_retrieved and coverage < 0.5:
                res.failure_category = "retrieval_miss"
                res.failure_reasons.append("the passage containing the expected facts was not retrieved")
            elif not grounded or contradicted:
                res.failure_category = "hallucination"
                claims = verdict.unsupported_claims[:3] if verdict else []
                res.failure_reasons.append(f"answer contains unsupported or contradicted claims {claims}".strip())
            else:
                res.failure_category = "prompt_defect"
                missing = [c.fact for c in checks if not c.covered]
                if missing:
                    res.failure_reasons.append(f"evidence was retrieved but facts were missed: {missing[:3]}")
                if not contract_ok:
                    res.failure_reasons.append("citation contract violated (missing or invalid citations)")
        return res
