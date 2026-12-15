"""Grounded question answering over the knowledge base.

Guarantees, enforced in code rather than hoped for from the prompt:
- the answer may only cite passages that were retrieved; invalid citations are removed
- an answer without any valid citation is not shown as an answer (falls back to passages)
- if retrieval finds nothing relevant, the assistant abstains and points to HR
- personal data is masked from the question before it reaches the LLM
"""
from __future__ import annotations

import re
from typing import Any

import httpx

from app import config, privacy
from app.kb.retrieve import get_index

ABSTAIN = ("I couldn't find this in the travel guidelines available to me. "
           "Please ask the HR travel team – they can give you a binding answer.")
MIN_COVERAGE = 0.25  # share of (IDF-weighted) question terms that the best passage must contain
MIN_VOCAB = 0.35     # share of question words known to the knowledge base at all
MIN_DENSE = 0.55     # or: cosine similarity of the best passage (when embeddings are on)
# MIN_COVERAGE / MIN_VOCAB are tuned on the DEV half of eval/kb/questions.jsonl (python -m eval.kb_eval)


def should_abstain(coverage: float, vocab: float, dense: float) -> bool:
    """Answer if the best passage covers the question well OR the question is clearly in-domain,
    or if embeddings say the passage is semantically close."""
    return coverage < MIN_COVERAGE and vocab < MIN_VOCAB and dense < MIN_DENSE

PROMPT = """You answer questions from staff about business-travel expenses.
Use ONLY the numbered guideline passages below. Cite every statement with its passage number
in square brackets, e.g. [1]. If the passages do not answer the question, reply exactly:
NOT_IN_GUIDELINES
Answer in the language of the question, in at most 5 sentences. Do not invent amounts or rules.

Passages:
{passages}

Question: {question}
Answer:"""


def _llm(prompt: str) -> str:
    r = httpx.post(f"{config.OLLAMA_URL}/api/chat", timeout=config.LLM_TIMEOUT, json={
        "model": config.LLM_MODEL, "stream": False, "options": {"temperature": 0, "seed": 42},
        "messages": [{"role": "user", "content": prompt}]})
    r.raise_for_status()
    return r.json()["message"]["content"].strip()


def ask(question: str, k: int = 4, use_llm: bool = True) -> dict[str, Any]:
    q, _ = privacy.mask_text(question)
    hits = get_index().search(q, k=k)
    sources = [{"n": i + 1, "id": h.chunk["id"], "doc": h.chunk["doc"], "title": h.chunk["title"],
                "text": h.chunk["text"], "score": round(h.score, 4)} for i, h in enumerate(hits)]
    best_cov = max((h.coverage for h in hits), default=0.0)
    best_dense = max((h.dense or 0.0 for h in hits), default=0.0)
    vocab = get_index().vocab_coverage(q)
    if not hits or should_abstain(best_cov, vocab, best_dense):
        # soft abstention: no answer, but show weakly related sections so the user can judge
        related = [s for s, h in zip(sources, hits) if h.bm25 > 0][:2] if vocab > 0 else []
        return {"answer": ABSTAIN, "mode": "abstain", "sources": related, "grounded": True}

    if use_llm:
        try:
            raw = _llm(PROMPT.format(question=q, passages="\n\n".join(
                f"[{s['n']}] {s['title']}\n{s['text']}" for s in sources)))
        except Exception:
            raw = None
        if raw is not None:
            if "NOT_IN_GUIDELINES" in raw:
                return {"answer": ABSTAIN, "mode": "abstain", "sources": sources, "grounded": True}
            valid = {s["n"] for s in sources}
            cited = {int(n) for n in re.findall(r"\[(\d+)\]", raw)}
            clean = re.sub(r"\[(\d+)\]", lambda m: m.group(0) if int(m.group(1)) in valid else "", raw)
            if cited & valid:
                used = [s for s in sources if s["n"] in cited]
                return {"answer": clean, "mode": "generated", "sources": used, "grounded": True}
            # uncited answer -> don't present it as the guideline's answer

    top = sources[0]
    return {"answer": f"The most relevant guideline section is “{top['title']}” [1]. See the passages below.",
            "mode": "extractive", "sources": sources[:3], "grounded": True}


def citations_for_rule(rule_id: str) -> list[dict]:
    return [{"id": c["id"], "doc": c["doc"], "title": c["title"]} for c in get_index().for_rule(rule_id)][:2]
