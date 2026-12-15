"""Evaluate extraction modes on the synthetic (or an approved real) dataset.

Metrics per mode
  field_accuracy     share of ground-truth fields extracted correctly
  receipt_exact      share of receipts with ALL fields correct
  error_flag_recall  of the wrong fields, how many were flagged (confidence < 0.6)
                     -> can a reviewer trust what is NOT flagged?
  false_flag_rate    of the correct fields, how many were flagged unnecessarily
  reproducibility    share of receipts with identical output over --runs runs
  sec_per_receipt    mean processing time

    python -m eval.run_eval --modes rules_only hybrid ai_only --runs 3
    python -m eval.run_eval --modes rules_only mock --files png      # OCR path

`mock` uses the deterministic fake LLM; its numbers say nothing about an LLM.
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import time
from datetime import date, datetime
from pathlib import Path

from app.extraction import llm, ocr, pipeline

FLAG = 0.6


def same(field: str, got, want) -> bool:
    if want is None:
        return got is None
    if got is None:
        return False
    if field in ("amount", "distance_km"):
        return abs(float(got) - float(want)) < 0.01
    if field in ("start", "end"):
        w = str(want)
        g = got.isoformat(timespec="minutes") if isinstance(got, datetime) else str(got)
        return g.startswith(w) if len(w) == 10 else g[:16] == w[:16]
    if field == "doc_date":
        return (got.isoformat() if isinstance(got, date) else str(got)) == want
    if field in ("to_location", "from_location", "vendor"):
        return str(want).lower() in str(got).lower() or str(got).lower() in str(want).lower()
    if field == "category":
        return getattr(got, "value", got) == want
    return got == want


def get(r, field):
    if field.startswith("meals."):
        return getattr(r.meals_included, field.split(".")[1])
    return getattr(r, field, None)


def signature(r) -> str:
    d = r.model_dump(exclude={"id", "evidence"}, mode="json")
    return json.dumps(d, sort_keys=True)


def run(data_dir: Path, mode: str, runs: int, ext: str) -> tuple[dict, list[dict]]:
    texts: dict[Path, str] = {}
    rows, sigs, times, pii_leaks = [], {}, [], []
    for trip in sorted(p for p in data_dir.iterdir() if p.is_dir()):
        truth = json.loads((trip / "ground_truth.json").read_text(encoding="utf-8"))["receipts"]
        names = (json.loads((trip / "application.json").read_text(encoding="utf-8"))["traveller"],)
        for name, want in truth.items():
            if not name.endswith(ext):
                continue
            path = trip / name
            data = path.read_bytes()
            if path not in texts:                      # OCR once, reuse across modes/runs
                texts[path] = ocr.extract_text(name, data)
            for k in range(runs):
                t0 = time.perf_counter()
                r = pipeline.process(name, data, mode=mode, text=texts[path], known_names=names)
                pii_leaks.extend(n for n in names if n.lower() in r.raw_text.lower())
                times.append(time.perf_counter() - t0)
                sigs.setdefault(str(path), set()).add(signature(r))
                if k:
                    continue
                for field, w in want.items():
                    g = get(r, field)
                    ev = r.evidence.get(field)
                    flagged = ev is None and g is None and w is not None or (ev is not None and ev.confidence < FLAG)
                    rows.append({"mode": mode, "trip": trip.name, "file": name, "field": field,
                                 "want": w, "got": str(g), "correct": same(field, g, w), "flagged": flagged})
    wrong = [x for x in rows if not x["correct"]]
    right = [x for x in rows if x["correct"]]
    by_receipt: dict[str, bool] = {}
    for x in rows:
        key = x["trip"] + "/" + x["file"]
        by_receipt[key] = by_receipt.get(key, True) and x["correct"]
    m = {
        "mode": mode, "files": ext, "fields": len(rows),
        "field_accuracy": round(len(right) / len(rows), 3) if rows else None,
        "receipt_exact": round(sum(by_receipt.values()) / len(by_receipt), 3) if by_receipt else None,
        "error_flag_recall": round(sum(x["flagged"] for x in wrong) / len(wrong), 3) if wrong else None,
        "false_flag_rate": round(sum(x["flagged"] for x in right) / len(right), 3) if right else None,
        "reproducibility": round(sum(len(s) == 1 for s in sigs.values()) / len(sigs), 3) if sigs else None,
        "sec_per_receipt": round(statistics.mean(times), 3) if times else None,
        "name_leaks": len(pii_leaks),     # traveller names left in stored text (should be 0)
    }
    return m, rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="eval/data")
    ap.add_argument("--modes", nargs="+", default=["rules_only", "hybrid", "ai_only"])
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--files", default="txt", choices=["txt", "png"])
    ap.add_argument("--out", default="eval/results")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    have_llm = llm.is_available()
    summary = []
    for mode in a.modes:
        if mode in ("hybrid", "ai_only") and not have_llm:
            print(f"skip {mode}: Ollama not reachable (start it and pull the model, see README)")
            continue
        m, rows = run(Path(a.data), mode, a.runs, "." + a.files)
        summary.append(m)
        with open(out / f"fields_{mode}_{a.files}.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    if not summary:
        return
    keys = list(summary[0].keys())
    print(" | ".join(keys))
    for m in summary:
        print(" | ".join(str(m[k]) for k in keys))
    (out / f"summary_{a.files}.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
