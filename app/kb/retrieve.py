"""Hybrid retrieval: BM25 keyword search + dense embeddings, fused with Reciprocal Rank Fusion.

BM25 needs no model and is exact on terms like "Tagegeld" or "Übernachtung"; embeddings catch
paraphrases ("free lunch at the conference" ~ "meals provided free of charge"). Either part
works alone, so retrieval degrades gracefully when Ollama is down.
"""
from __future__ import annotations

import json
import math
import re
import threading
import unicodedata
from collections import Counter
from dataclasses import dataclass

from app import config
from app.kb import embeddings, ingest

STOP = set("""a an the and or of to in on for is are was be by with at as it this that from if i my me do does
can how what when which who why will would there their not no yes any per now much many get got
should need must may might have has had you your our we they he she them about please also
der die das und oder ein eine einer eines ist sind war wird werden für fur mit bei von zu im in am an auf
den dem des ich mein meine wie was wann wer warum nicht kein keine ja gibt es""".split())

# small bilingual synonym map so English questions find German terms and vice versa
SYNONYMS = {
    "tagegeld": ["per", "diem", "daily", "allowance"], "verpflegung": ["meal", "allowance"],
    "uebernachtung": ["hotel", "accommodation", "overnight"], "hotel": ["accommodation"],
    "fruehstueck": ["breakfast"], "mittagessen": ["lunch"], "abendessen": ["dinner"],
    "fahrtkosten": ["travel", "costs", "transport"], "zug": ["train"], "bahn": ["train"],
    "beleg": ["receipt"], "quittung": ["receipt"], "rechnung": ["invoice", "receipt"],
    "auto": ["car"], "pkw": ["car"], "privat": ["private"],
    "frist": ["deadline"], "verloren": ["lost"], "tagung": ["conference"], "konferenz": ["conference"],
    "taxi": ["taxi"], "waehrung": ["currency"], "datenschutz": ["privacy", "personal", "data"],
    "erstattet": ["reimbursed"], "erstattung": ["reimbursed"], "fahrschein": ["ticket", "receipt"],
    "food": ["meal"], "meals": ["meal"], "eat": ["meal"], "lodging": ["accommodation", "hotel"],
    "urlaub": ["holiday", "private"], "ganz": ["full"], "voll": ["full"], "tag": ["day"], "tage": ["day"],
    "kost": ["costs"], "geld": ["allowance"], "erstatt": ["reimbursed"], "bekomm": ["paid"],
    "ticket": ["ticket", "receipt"], "fahrkart": ["ticket", "train"], "gebuehr": ["fee"],
    "km": ["kilometre"], "kilometer": ["kilometre"], "mile": ["kilometre"],
    "reimburse": ["reimbursed"], "refund": ["reimbursed"], "money": ["paid", "allowance"],
}


def _fold(s: str) -> str:
    s = s.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


def _stem(t: str) -> str:
    for suf in ("ungen", "ung", "en", "er", "es", "e", "s", "n"):
        if len(t) > len(suf) + 3 and t.endswith(suf):
            return t[: -len(suf)]
    return t


def tokenize(text: str, expand: bool = False, vocab: set[str] | None = None) -> list[str]:
    raw = [t for t in re.findall(r"[a-z0-9]+", _fold(text)) if t not in STOP and len(t) > 1]
    toks = [_stem(t) for t in raw]
    if vocab:                                  # German compounds: "urlaubstagen" -> "urlaub" + "tag"
        toks += [p for t in toks if t not in vocab for p in _split_compound(t, vocab)]
    if expand:
        extra = [s for r, t in zip(raw, toks) for s in SYNONYMS.get(r, SYNONYMS.get(t, []))]
        extra += [s for t in toks for p in _split_compound(t, set(SYNONYMS)) for s in SYNONYMS.get(p, [])]
        toks += [_stem(s) for s in extra]
    return toks


def _split_compound(t: str, vocab: set[str]) -> list[str]:
    if len(t) < 8:
        return []
    for i in range(4, len(t) - 2):
        a, b = t[:i], t[i:]
        b2 = b[1:] if b.startswith("s") else b             # Fugen-s
        if a in vocab and (_stem(b) in vocab or _stem(b2) in vocab or b2 in vocab):
            return [a, _stem(b2) if _stem(b2) in vocab else _stem(b)]
    return []


@dataclass
class Hit:
    chunk: dict
    score: float
    bm25: float
    dense: float | None
    coverage: float = 0.0     # IDF-weighted share of query terms found in the chunk


class Index:
    def __init__(self, data: dict):
        self.chunks = data["chunks"]
        self.embed_model = data.get("embed_model")
        self.docs = [tokenize(c["title"] + " " + c["text"]) for c in self.chunks]
        self.df = Counter(t for d in self.docs for t in set(d))
        self.avgdl = sum(map(len, self.docs)) / max(1, len(self.docs))
        self.vocab = set(self.df) | set(SYNONYMS)
        self.by_rule: dict[str, list[dict]] = {}
        for c in self.chunks:
            for r in c.get("rule_ids", []):
                self.by_rule.setdefault(r, []).append(c)

    def bm25(self, q: list[str], k1: float = 1.4, b: float = 0.75) -> list[float]:
        n = len(self.docs)
        scores = []
        for d in self.docs:
            tf = Counter(d)
            s = 0.0
            for t in set(q):
                if t not in tf:
                    continue
                idf = math.log(1 + (n - self.df[t] + 0.5) / (self.df[t] + 0.5))
                s += idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * len(d) / self.avgdl))
            scores.append(s)
        return scores

    def idf(self, t: str) -> float:
        n = len(self.docs)
        return math.log(1 + (n - self.df.get(t, 0) + 0.5) / (self.df.get(t, 0) + 0.5))

    def coverage(self, query: str, chunk_index: int) -> float:
        """IDF-weighted share of query terms found in the chunk (0..1). Used to decide abstention."""
        q = set(tokenize(query, expand=False, vocab=self.vocab))
        if not q:
            return 0.0
        doc = set(self.docs[chunk_index])
        qx = {t: set(tokenize(t, expand=True, vocab=self.vocab)) for t in q}
        tot = sum(self.idf(t) for t in q)
        hit = sum(self.idf(t) for t in q if qx[t] & doc or t in doc)
        return hit / tot if tot else 0.0

    def vocab_coverage(self, query: str) -> float:
        """Share of the question's content words that the knowledge base knows at all (directly or
        via synonyms). Low for off-topic questions; complements `coverage` for abstention."""
        base = set(tokenize(query, vocab=self.vocab))
        if not base:
            return 0.0
        known = sum(1 for t in base if t in self.df or set(tokenize(t, expand=True, vocab=self.vocab)) & set(self.df))
        return known / len(base)

    def search(self, query: str, k: int = 4, use_dense: bool = True, expand: bool = True,
               compounds: bool = True) -> list[Hit]:
        """expand/compounds/use_dense exist so each component can be ablated in eval/kb_eval.py."""
        kw = self.bm25(tokenize(query, expand=expand, vocab=self.vocab if compounds else None))
        dense: list[float] | None = None
        if use_dense and self.embed_model and all(c.get("embedding") for c in self.chunks):
            try:
                qv = embeddings.embed([query])[0]
                dense = [embeddings.cosine(qv, c["embedding"]) for c in self.chunks]
            except Exception:
                dense = None
        rank_kw = {i: r for r, i in enumerate(sorted(range(len(kw)), key=lambda i: -kw[i]))}
        fused = []
        for i in range(len(self.chunks)):
            s = 1 / (60 + rank_kw[i]) if kw[i] > 0 else 0.0
            if dense is not None:
                rank_d = sorted(range(len(dense)), key=lambda j: -dense[j]).index(i)
                s += 1 / (60 + rank_d)
            fused.append(s)
        order = sorted(range(len(self.chunks)), key=lambda i: -fused[i])[:k]
        return [Hit(self.chunks[i], fused[i], kw[i], dense[i] if dense else None, self.coverage(query, i))
                for i in order if fused[i] > 0]

    def for_rule(self, rule_id: str) -> list[dict]:
        """Guideline sections linked to a rule id (exact, then by prefix: a.b.c -> a.b -> a)."""
        parts = rule_id.split(".")
        for n in range(len(parts), 0, -1):
            hit = self.by_rule.get(".".join(parts[:n]))
            if hit:
                return hit
        return []


_index: Index | None = None
_lock = threading.Lock()


def get_index(rebuild: bool = False) -> Index:
    global _index
    with _lock:
        if _index is None or rebuild:
            p = ingest.index_path()
            data = json.loads(p.read_text(encoding="utf-8")) if p.exists() and not rebuild else ingest.build(
                embed=config.KB_EMBEDDINGS)
            _index = Index(data)
        return _index
