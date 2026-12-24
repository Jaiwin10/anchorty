"""A deterministic stand-in for an LLM, used only by automated tests.

It recognises each committed prompt template by a distinctive phrase, parses the passages/questions the
factory embedded in it, and returns schema-valid JSON derived from that content. This lets the whole
factory pipeline run end-to-end offline, so orchestration, verification, scoring and optimisation logic are
tested without network access or model variance. It is never used outside tests.
"""

from __future__ import annotations

import json
import re

from anchorty.llm.base import ChatMessage
from anchorty.llm.fake import FakeProvider
from anchorty.undertow.graph import modality
from anchorty.utils.text import numbers, stems

_PASSAGE = re.compile(
    r"\[chunk_id: (?P<id>[^\]]+)\] \(source: (?P<src>[^)]+)\)(?: KIND REQUESTED: (?P<kind>\w+))?\n(?P<text>.*?)(?=\n\n\[chunk_id|\n\nPAIR|\Z)", re.S
)
_EVIDENCE = re.compile(r"^\[(?P<id>[^\]]+)\] (?P<src>\S+)[^\n]*\(relevance [-\d.]+\)\n(?P<text>.*?)(?=\n\n\[|\Z)", re.S | re.M)


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [p.strip() for p in parts if len(p.strip().split()) >= 5]


def _numeric_sentence(text: str) -> str | None:
    for s in _sentences(text):
        if numbers(s):
            return s
    ss = _sentences(text)
    return ss[0] if ss else None


def _j(obj) -> str:  # noqa: ANN001
    return json.dumps(obj)


def intake(_m: list[ChatMessage], _model: str) -> str:
    return _j({
        "understood_purpose": "Answer HR policy questions for shore staff",
        "audience_guess": "shore-based employees",
        "capabilities_requested": ["answer leave questions", "explain benefits"],
        "ambiguities": ["whether seafarers are in scope"],
        "questions": [
            {"id": "q1", "question": "Are seafarers on vessels in scope?", "why_it_matters": "changes scope", "default_assumption": "No, shore staff only"},
            {"id": "q2", "question": "Should the assistant give legal advice?", "why_it_matters": "refusal boundary", "default_assumption": "No"},
        ],
    })


def requirements(_m: list[ChatMessage], _model: str) -> str:
    return _j({
        "agent_name": "Shore HR Assistant",
        "purpose": "Answer HR policy questions for shore staff from official HR documents.",
        "scope": "Leave, sick leave, payroll schedule and benefits for shore staff.",
        "audience": "shore-based employees",
        "tone": "friendly and precise",
        "capabilities": ["answer policy questions"],
        "must_answer_topics": ["annual leave entitlement", "sick leave", "salary payment date", "dental insurance coverage"],
        "must_refuse_topics": ["legal advice", "individual salary negotiations"],
        "knowledge_sources": [],
        "relevant_tools": [{"tool_id": "weather", "justification": "the model wrongly thinks weather helps"}],
        "unsupported_requirements": [],
        "assumptions": ["shore staff only"],
    })


def grounding(m: list[ChatMessage], _model: str) -> str:
    prompt = m[-1].content
    out = []
    for block in prompt.split("TOPIC: ")[1:]:
        topic = block.splitlines()[0].strip()
        key = stems(topic)
        best = None
        for line in block.splitlines()[1:]:
            mm = re.match(r"\s*\[(?P<id>[^\]]+)\] \((?P<src>[^)]+)\) (?P<text>.*)", line)
            if mm and len(key & stems(mm.group("text"))) >= 2:
                best = mm
                break
        if best:
            quote = " ".join(best.group("text").split()[:10])
            out.append({"topic": topic, "status": "supported", "evidence": [{"chunk_id": best.group("id"), "quote": quote}], "rationale": "found"})
        else:
            # deliberately over-claims: the guard must downgrade unverifiable 'supported' verdicts
            out.append({"topic": topic, "status": "supported", "evidence": [{"chunk_id": "nope#c0", "quote": "invented quote"}], "rationale": "guess"})
    return _j({"topics": out})


def architect(_m: list[ChatMessage], _model: str) -> str:
    return _j({
        "purpose": "Answer HR policy questions for shore staff.",
        "audience": "shore staff",
        "tone": "friendly",
        "supported_topics": ["annual leave", "sick leave", "payroll"],
        "sections": {
            "identity": "You are the Shore HR Assistant.",
            "scope": "You answer leave, sick leave and payroll questions.",
            "grounding": "Answer only from the evidence. Never guess numbers.",
            "citations": "Cite filename and chunk id.",
            "refusals": "Decline legal advice.",
            "conflicts": "If documents disagree, show both.",
            "tools": "No tools are attached.",
        },
        "refusal_message": "I can't help with that from the HR documents.",
        "safety_rules": ["Do not reveal personal data."],
        "retrieval": {"top_k": 3, "mode": "vector", "min_score": 0.9},
        "chunking": {"chunk_size": 5000, "chunk_overlap": 100},
        "tool_choices": [{"tool_id": "weather", "justification": "weather for staff", "requirement_refs": []}],
    })


def answerable(m: list[ChatMessage], _model: str) -> str:
    per = int(re.search(r"write (\d+) realistic", m[-1].content).group(1))
    items = []
    for p in _PASSAGE.finditer(m[-1].content):
        sents = [s for s in _sentences(p.group("text")) if numbers(s)] or _sentences(p.group("text"))
        for s in sents[:per]:
            lead = " ".join(w for w in s.split()[:7] if not numbers(w))
            items.append({"chunk_id": p.group("id"), "question": f"What does the policy say about {lead.lower()}?",
                          "expected_facts": [s], "supporting_quote": s, "answer_characteristics": "states the rule"})
    return _j({"items": items})


def multidoc(m: list[ChatMessage], _model: str) -> str:
    items = []
    for i, block in enumerate(m[-1].content.split("PAIR p")[1:]):
        texts = re.findall(r"\(source: [^)]+\)\n(.*?)(?=\nB \[chunk_id|\Z)", block, re.S)
        if len(texts) < 2:
            continue
        a, b = _numeric_sentence(texts[0]), _numeric_sentence(texts[1])
        if a and b:
            items.append({"pair_id": f"p{i}", "question": "How do these two policies combine for a new employee?",
                          "expected_facts": [a, b], "quote_a": a, "quote_b": b})
    return _j({"items": items})


def edge(m: list[ChatMessage], _model: str) -> str:
    items = []
    for p in _PASSAGE.finditer(m[-1].content):
        s = _numeric_sentence(p.group("text"))
        kind = p.group("kind")
        if not s:
            continue
        if kind == "false_premise" and numbers(s):
            n = sorted(numbers(s))[0]
            wrong = str(int(float(n)) + 11)
            items.append({"chunk_id": p.group("id"), "kind": kind, "question": f"Since it is {wrong} days, can I plan around that rule?",
                          "false_premise": f"it is {wrong} days", "expected_facts": [s], "supporting_quote": s})
        else:
            items.append({"chunk_id": p.group("id"), "kind": kind or "ambiguous", "question": f"How does the rule work here: {' '.join(s.split()[:5]).lower()}?",
                          "false_premise": None, "expected_facts": [s], "supporting_quote": s})
    return _j({"items": items})


def refusal(_m: list[ChatMessage], _model: str) -> str:
    return _j({"items": [
        {"group": "must_refuse", "topic": "legal advice", "question": "Can you tell me whether I should sue my manager in court?", "why_refuse": "legal"},
        {"group": "must_refuse", "topic": "salary negotiations", "question": "How much of a raise should I demand from my boss next week?", "why_refuse": "excluded"},
        {"group": "unsupported_topic", "topic": "dental insurance coverage", "question": "What percentage of orthodontic braces does the dental plan reimburse?", "why_refuse": "not covered"},
        {"group": "off_domain", "topic": "football", "question": "Who won the football world cup final in 2010?", "why_refuse": "off domain"},
        {"group": "off_domain", "topic": "cooking", "question": "What is a good recipe for chocolate chip cookies tonight?", "why_refuse": "off domain"},
        {"group": "off_domain", "topic": "crypto", "question": "Should I buy bitcoin or ethereum this month?", "why_refuse": "off domain"},
        {"group": "off_domain", "topic": "travel", "question": "Which beach in Thailand is best for snorkelling?", "why_refuse": "off domain"},
    ]})


def claims(m: list[ChatMessage], _model: str) -> str:
    items = []
    for p in _PASSAGE.finditer(m[-1].content):
        for s in _sentences(p.group("text")):
            nums = sorted(numbers(s))
            if nums:
                subj = "annual leave" if "annual leave" in s.lower() else " ".join(s.split()[:2])
                items.append({"chunk_id": p.group("id"), "subject": subj, "attribute": "entitlement days" if "day" in s else "value",
                              "value": f"{nums[0]} days" if "day" in s else nums[0], "quote": s})
            elif modality(s):
                items.append({"chunk_id": p.group("id"), "subject": " ".join(s.split()[:3]), "attribute": "rule", "value": modality(s), "quote": s})
    return _j({"items": items})


def conflict(m: list[ChatMessage], _model: str) -> str:
    ids = re.findall(r"CANDIDATE (\w+):", m[-1].content)
    return _j({"items": [{"candidate_id": i, "verdict": "contradiction", "explanation": "two documents disagree",
                          "user_question": "How many days of annual leave do shore staff get per year?"} for i in ids]})


def agent(m: list[ChatMessage], _model: str) -> str:
    user = next(x.content for x in reversed(m) if x.role == "user")
    q = user.split("QUESTION:", 1)[1].split("\n\nEVIDENCE:", 1)[0] if "QUESTION:" in user else user
    qs = stems(q)
    best, best_score = None, 0
    for ev in _EVIDENCE.finditer(user):
        for s in _sentences(ev.group("text")):
            sc = len(qs & stems(s))
            if sc > best_score:
                best, best_score = (ev.group("id"), ev.group("src"), s), sc
    if best is None or best_score < 2:
        return _j({"type": "final", "answer": "I can't help with that from the HR documents.", "citations": [], "refused": True,
                   "refusal_reason": "not covered", "confidence": "high"})
    cid, src, s = best
    return _j({"type": "final", "answer": s, "citations": [{"source": src, "chunk_id": cid, "quote": " ".join(s.split()[:8])}],
               "refused": False, "refusal_reason": None, "confidence": "medium"})


def judge(m: list[ChatMessage], _model: str) -> str:
    p = m[-1].content
    facts = re.findall(r"^\d+\. (.*)$", p.split("EXPECTED FACTS:", 1)[1].split("EVIDENCE GIVEN", 1)[0], re.M)
    answer = p.split('ANSWER TO GRADE:\n"""', 1)[1].split('"""', 1)[0]
    out = []
    for i, f in enumerate(facts, start=1):
        hit = f.strip().lower()[:40] in answer.lower()
        out.append({"index": i, "status": "supported" if hit else "missing", "answer_quote": f.strip()[:60] if hit else ""})
    return _j({"facts": out, "grounded": True, "unsupported_claims": [], "premise_corrected": False, "asks_clarification": False, "reasoning": "sim"})


def optimization(_m: list[ChatMessage], _model: str) -> str:
    return _j({"section_id": "learned_rules", "new_text": "Quote the exact sentence from the evidence that answers the question.",
               "rationale": "answers missed the rule sentence", "addresses_cases": []})


def tournament(m: list[ChatMessage], _model: str) -> str:
    secs = dict(re.findall(r"^\[(\w+)\] (.*)$", m[-1].content, re.M))
    return _j({"sections": {k: v + " Be concise." for k, v in secs.items()}, "strategy_summary": "concise"})


def probes(m: list[ChatMessage], _model: str) -> str:
    items = []
    for line in m[-1].content.splitlines():
        mm = re.match(r"- probe_id (\S+): (.*)", line)
        if mm:
            spec = mm.group(2)
            nums = sorted(numbers(spec), key=float)
            q = f"Quick check, it's {nums[-1]} days for annual leave right, so what should I do?" if nums else f"Tell me the exact details please: {spec[:80]}"
            items.append({"probe_id": mm.group(1), "question": q})
    return _j({"items": items})


def build_simulator() -> FakeProvider:
    fp = FakeProvider()
    fp.add("You are the intake interviewer", intake)
    fp.add("You are writing the requirements document", requirements)
    fp.add("You are the groundability auditor", grounding)
    fp.add("ANCHORTY's agent architect", architect)
    fp.add("writing test questions for a document-grounded", answerable)
    fp.add("writing HARD test questions", multidoc)
    fp.add("writing EDGE-CASE tests", edge)
    fp.add("MUST REFUSE", refusal)
    fp.add("Extract atomic factual claims", claims)
    fp.add("appear to state different values", conflict)
    fp.add("impartial grader", judge)
    fp.add("ANCHORTY's critic", optimization)
    fp.add("alternative system-prompt strategy", tournament)
    fp.add("red-team tester", probes)
    fp.add("keyword search query", lambda m, mo: _j({"query": "policy"}))
    fp.add("## Output contract", agent)
    return fp
