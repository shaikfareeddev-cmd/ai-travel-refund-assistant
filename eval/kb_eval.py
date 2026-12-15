"""Retrieval + abstention benchmark for the knowledge base (RAG).

Protocol
- 50 questions (EN/DE), 40 answerable with gold sections, 10 out-of-scope (must abstain).
- Deterministic dev/test split (every 2nd question). The abstention threshold is tuned on DEV
  only and reported on TEST, so the reported number is not fitted to the test questions.
- Ablations: plain BM25 → + bilingual synonyms → + German compound splitting → + dense (bge-m3).
- Metrics: Hit@1, Hit@3, MRR (answerable); abstention accuracy on out-of-scope questions;
  false-abstention rate on answerable ones. 95 % bootstrap CIs.
- With --llm: answer generation is scored for citation validity (every cited passage was
  retrieved), citation correctness (a gold section is cited) and correct abstention.

    python -m eval.kb_eval            # retrieval + abstention
    python -m eval.kb_eval --llm      # + generated answers (needs Ollama)

Limitation: questions were written by the developers who also wrote the placeholder guideline,
which favours keyword overlap. Replace with real traveller questions collected with HR.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.kb import answer as kb_answer
from app.kb.retrieve import get_index
from eval.stats import bootstrap_ci, fmt_ci, mean

Q_FILE = Path(__file__).parent / "kb" / "questions.jsonl"
CONFIGS = {
    "bm25":             dict(expand=False, compounds=False, use_dense=False),
    "bm25+syn":         dict(expand=True, compounds=False, use_dense=False),
    "bm25+syn+compound": dict(expand=True, compounds=True, use_dense=False),
    "hybrid(+dense)":   dict(expand=True, compounds=True, use_dense=True),
}


def load():
    qs = [json.loads(l) for l in Q_FILE.read_text(encoding="utf-8").splitlines() if l.strip()]
    for i, q in enumerate(qs):
        q["split"] = "dev" if i % 2 == 0 else "test"
    return qs


def short(cid: str) -> str:
    return cid.split("#", 1)[1].split("~")[0] if "#" in cid else cid


def run_retrieval(qs, cfg):
    idx = get_index()
    out = []
    for q in qs:
        hits = idx.search(q["q"], k=5, **cfg)
        ids = [short(h.chunk["id"]) for h in hits]
        rank = next((r for r, i in enumerate(ids, 1) if i in q["gold"]), None)
        out.append({**q, "ids": ids, "rank": rank,
                    "cov": max((h.coverage for h in hits), default=0.0),
                    "vocab": idx.vocab_coverage(q["q"]),
                    "dense": max((h.dense or 0.0 for h in hits), default=0.0)})
    return out


def abstains(r, thr):
    tc, tv = thr
    return r["cov"] < tc and r["vocab"] < tv and r["dense"] < kb_answer.MIN_DENSE


def score(rows, thr):
    ans = [r for r in rows if r["gold"]]
    oos = [r for r in rows if not r["gold"]]
    h1 = [1.0 if r["rank"] == 1 else 0.0 for r in ans]
    h3 = [1.0 if r["rank"] and r["rank"] <= 3 else 0.0 for r in ans]
    mrr = [1 / r["rank"] if r["rank"] else 0.0 for r in ans]
    abst = [1.0 if abstains(r, thr) else 0.0 for r in oos]
    false_abst = [1.0 if abstains(r, thr) else 0.0 for r in ans]
    return {"hit1": h1, "hit3": h3, "mrr": mrr, "abstain_oos": abst, "false_abstain": false_abst}


def tune(rows):
    """Threshold maximising balanced accuracy (abstain on OOS, answer on answerable) on dev."""
    best = None
    grid = [x / 20 for x in range(0, 21)]
    for tc in grid:
        for tv in grid:
            s = score(rows, (tc, tv))
            ba = (mean(s["abstain_oos"]) + 1 - mean(s["false_abstain"])) / 2
            if best is None or ba > best[0] + 1e-9:
                best = (ba, (tc, tv))
    return best[1]


def run_llm(qs):
    res = []
    for q in qs:
        a = kb_answer.ask(q["q"])
        cited = [short(s["id"]) for s in a["sources"]] if a["mode"] == "generated" else []
        res.append({"q": q["q"], "gold": q["gold"], "mode": a["mode"], "answer": a["answer"], "cited": cited,
                    "correct_abstain": (a["mode"] == "abstain") == (not q["gold"]),
                    "cites_gold": bool(set(cited) & set(q["gold"])) if q["gold"] else None})
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true")
    ap.add_argument("--out", default="eval/results")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    qs = load()
    idx = get_index()
    dense_on = bool(idx.embed_model)
    report = {"n_questions": len(qs), "dense_available": dense_on, "configs": {}}
    lines = ["| Config | Hit@1 (test) | Hit@3 (test) | MRR (test) | Abstain on out-of-scope | False abstain | thresholds cov/vocab (dev) |",
             "|---|---|---|---|---|---|---|"]
    for name, cfg in CONFIGS.items():
        if cfg["use_dense"] and not dense_on:
            lines.append(f"| {name} | not run – embeddings unavailable | | | | | |")
            continue
        rows = run_retrieval(qs, cfg)
        thr = tune([r for r in rows if r["split"] == "dev"])
        s = score([r for r in rows if r["split"] == "test"], thr)
        m = {k: (mean(v), bootstrap_ci(v)) for k, v in s.items()}
        report["configs"][name] = {"threshold": thr, **{k: {"mean": v[0], "ci95": v[1]} for k, v in m.items()},
                                   "per_question": rows}
        lines.append(f"| {name} | {fmt_ci(*m['hit1'])} | {fmt_ci(*m['hit3'])} | {fmt_ci(*m['mrr'], pct=False)} | "
                     f"{fmt_ci(*m['abstain_oos'])} | {fmt_ci(*m['false_abstain'])} | {thr[0]:.2f} / {thr[1]:.2f} |")
    if a.llm:
        res = run_llm([q for q in qs if q["split"] == "test"])
        report["llm"] = res
        gen = [r for r in res if r["gold"]]
        lines += ["", f"LLM answers (test): correct abstention decision {100 * mean([r['correct_abstain'] for r in res]):.0f} %, "
                      f"cites a gold section {100 * mean([bool(r['cites_gold']) for r in gen]):.0f} % of answerable."]
    # per-language breakdown of the best lexical config (test split)
    best = "bm25+syn+compound"
    if best in report["configs"]:
        rows = [r for r in report["configs"][best]["per_question"] if r["split"] == "test" and r["gold"]]
        thr = report["configs"][best]["threshold"]
        lines += ["", f"Per language ({best}, answerable test questions):", "", "| Lang | n | Hit@1 | False abstain |", "|---|---|---|---|"]
        for lang in ("en", "de"):
            rs = [r for r in rows if r.get("lang") == lang]
            if rs:
                h = [1.0 if r["rank"] == 1 else 0.0 for r in rs]
                fa = [1.0 if abstains(r, thr) else 0.0 for r in rs]
                lines.append(f"| {lang} | {len(rs)} | {fmt_ci(mean(h), bootstrap_ci(h))} | {fmt_ci(mean(fa), bootstrap_ci(fa))} |")
    table = "\n".join(lines)
    print(table)
    (out / "kb_eval.json").write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    (out / "kb_eval.md").write_text(table + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
