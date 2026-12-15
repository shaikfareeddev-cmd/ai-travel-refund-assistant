"""Reproducible experiment suite for the extraction pipeline and the end-to-end workflow.

E1  Extraction accuracy by mode x scan quality (robustness)
    modes: rules_only, ai_only, hybrid (LLM modes need Ollama); levels 0-3 of eval/degrade.py
    metrics: field accuracy, receipt exact match - 95 % cluster-bootstrap CIs (resampling receipts)
E2  Paired comparison of modes on identical fields: exact McNemar test
E3  Confidence quality: ECE, reliability bins, AUROC of (1 - confidence) for detecting errors,
    error-flag recall / false-flag rate at the UI threshold (0.6)
E4  End-to-end claims with a simulated traveller (oracle answers from ground truth):
    claim total exact-match, mean absolute error (EUR), questions per claim, corrections,
    completeness before vs. after the dialogue. Simulation, NOT a user study.
E5  Per-field accuracy (error analysis)

    python -m eval.experiments --trips 30 --levels 0 1 2 3 --modes rules_only hybrid ai_only
    python -m eval.experiments --quick          # 8 trips, levels 0 and 2

Writes eval/results/REPORT.md (+ figures, raw JSON). Every run records seeds, versions and a
hash of the source code so results can be traced to the exact code that produced them.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import random
import subprocess
import time
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

from app import config
from app.extraction import llm, ocr, pipeline
from app.models import Case, Category, MealsIncluded, Receipt, TripApplication
from eval import degrade
from eval.generate_synthetic import make_trip
from eval.run_eval import get, same
from eval.stats import bootstrap_ci_grouped, calibration, fmt_ci, mcnemar, mean

ROOT = Path(__file__).resolve().parent.parent
FLAG = 0.6


# ----------------------------------------------------------------- dataset
def build_dataset(n_trips: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    return [make_trip(rng, i) for i in range(n_trips)]


def ocr_cached(text: str, level: int, seed: int, cache: Path) -> tuple[str, bytes]:
    key = hashlib.sha256(f"{level}|{seed}|{config.OCR_PREPROCESS}|{text}".encode()).hexdigest()[:20]
    f = cache / f"{key}.txt"
    img = degrade.render(text, level, seed)
    if f.exists():
        return f.read_text(encoding="utf-8"), img
    t = ocr.extract_text("r.png", img)
    f.write_text(t, encoding="utf-8")
    return t, img


# ----------------------------------------------------------------- E1-E3, E5
def run_extraction(trips, levels, modes, cache):
    rows = []
    for lv in levels:
        for t in trips:
            for name, txt in sorted(t["receipts"].items()):
                seed = sum(map(ord, t["id"] + name)) * 31 + lv          # deterministic per receipt+level
                text, img = ocr_cached(txt, lv, seed, cache)
                for mode in modes:
                    t0 = time.perf_counter()
                    r = pipeline.process(name.replace(".txt", ".png"), img, mode=mode, text=text,
                                         known_names=(t["application"]["traveller"],))
                    dt = time.perf_counter() - t0
                    for field, want in t["truth"][name].items():
                        g = get(r, field)
                        ev = r.evidence.get(field)
                        conf = ev.confidence if ev else 0.0
                        rows.append({"level": lv, "mode": mode, "trip": t["id"], "receipt": f"{t['id']}/{name}",
                                     "field": field, "correct": same(field, g, want), "conf": conf,
                                     "flagged": conf < FLAG, "sec": dt})
    return rows


def auroc(scores: list[float], positives: list[bool]) -> float | None:
    """Probability that a random error gets a higher 'suspicion' score than a random correct field."""
    pos = [s for s, p in zip(scores, positives) if p]
    neg = [s for s, p in zip(scores, positives) if not p]
    if not pos or not neg:
        return None
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def summarize_extraction(rows, levels, modes):
    out = {}
    for lv in levels:
        for mode in modes:
            rs = [r for r in rows if r["level"] == lv and r["mode"] == mode]
            if not rs:
                continue
            by_rc = defaultdict(list)
            for r in rs:
                by_rc[r["receipt"]].append(1.0 if r["correct"] else 0.0)
            groups = list(by_rc.values())
            exact = [1.0 if all(g) else 0.0 for g in groups]
            wrong = [r for r in rs if not r["correct"]]
            right = [r for r in rs if r["correct"]]
            cal = calibration([r["conf"] for r in rs], [r["correct"] for r in rs])
            out[(lv, mode)] = {
                "n_fields": len(rs), "n_receipts": len(groups),
                "acc": mean([x for g in groups for x in g]), "acc_ci": bootstrap_ci_grouped(groups),
                "exact": mean(exact), "exact_ci": bootstrap_ci_grouped([[e] for e in exact]),
                "ece": cal["ece"], "bins": cal["bins"],
                "auroc": auroc([1 - r["conf"] for r in rs], [not r["correct"] for r in rs]),
                "flag_recall": mean([1.0 if r["flagged"] else 0.0 for r in wrong]) if wrong else None,
                "false_flag": mean([1.0 if r["flagged"] else 0.0 for r in right]) if right else None,
                "sec": mean([r["sec"] for r in rs]),
            }
    return out


def paired_tests(rows, levels, modes):
    res = []
    for lv in levels:
        for i, a in enumerate(modes):
            for b in modes[i + 1:]:
                ka = {(r["receipt"], r["field"]): r["correct"] for r in rows if r["level"] == lv and r["mode"] == a}
                kb = {(r["receipt"], r["field"]): r["correct"] for r in rows if r["level"] == lv and r["mode"] == b}
                keys = sorted(set(ka) & set(kb))
                if keys:
                    res.append({"level": lv, "a": a, "b": b, **mcnemar([ka[k] for k in keys], [kb[k] for k in keys])})
    return res


# ----------------------------------------------------------------- E4 end-to-end
def _gold_receipts(t) -> list[Receipt]:
    out = []
    for name, gt in t["truth"].items():
        kw = {"filename": name, "category": Category(gt["category"]), "amount": gt.get("amount")}
        for f in ("start", "end"):
            if gt.get(f):
                v = gt[f]
                kw[f] = datetime.fromisoformat(v if "T" in v else v + "T00:00")
        if gt.get("doc_date"):
            kw["doc_date"] = date.fromisoformat(gt["doc_date"])
        if gt.get("nights"):
            kw["nights"] = gt["nights"]
        kw["meals_included"] = MealsIncluded(breakfast=bool(gt.get("meals.breakfast")))
        r = Receipt(**kw)
        r.verified_by_traveller = True
        out.append(r)
    return out


def _facts_from_truth(t):
    dep = datetime.fromisoformat(t["truth"]["ticket_out.txt"]["start"])
    ret = datetime.fromisoformat(t["truth"]["ticket_back.txt"]["end"])
    return dep, ret, [date.fromisoformat(d) for d in t["private_days"]]


def gold_claim(t):
    from app import service
    app = TripApplication(**t["application"])
    c = Case(application=app, receipts=_gold_receipts(t))
    dep, ret, priv = _facts_from_truth(t)
    c.facts.departure_time, c.facts.return_time = dep, ret
    c.facts.private_days, c.facts.private_extension = priv, bool(priv)
    c.facts.locked = ["departure_time", "return_time", "private_extension"]
    service.refresh(c)
    return c


class Oracle:
    """Simulated traveller who answers truthfully from the ground truth and corrects fields
    that are wrong when asked about them. Counts interactions as an effort proxy."""

    def __init__(self, t):
        self.t = t
        self.questions = 0
        self.corrections = 0

    def answer(self, case, q):
        from app import questions
        self.questions += 1
        dep, ret, priv = _facts_from_truth(self.t)
        gt_by_file = {n.replace(".txt", ".png"): v for n, v in self.t["truth"].items()}
        if q.code == "departure_time":
            a = dep.isoformat()
        elif q.code == "return_time":
            a = ret.isoformat()
        elif q.code == "receipt_outside_trip":
            a = "Yes, it belongs to this trip"
        elif q.code == "hotel_breakfast":
            r = case.receipt(q.target["receipt"])
            a = bool(gt_by_file.get(r.filename, {}).get("meals.breakfast"))
        elif q.code == "private_extension":
            a = [d.isoformat() for d in priv]
        elif q.code == "meals_provided":
            a = {}
        elif q.code == "receipt_field":
            r = case.receipt(q.target["receipt"])
            want = gt_by_file.get(r.filename, {}).get(q.target["field"])
            a = want if want is not None else (q.options[0] if q.options else None)
            if want is not None and not same(q.target["field"], getattr(r, q.target["field"], None), want):
                self.corrections += 1
        else:
            a = None
        if a is None:
            return
        questions.apply_answer(case, q.id, a, actor="simulated")


def run_e2e(trips, level, mode, cache):
    from app import questions, service
    res = []
    for t in trips:
        gold = gold_claim(t)
        case = Case(application=TripApplication(**t["application"]))
        for name, txt in sorted(t["receipts"].items()):
            seed = sum(map(ord, t["id"] + name)) * 31 + level
            text, img = ocr_cached(txt, level, seed, cache)
            r = pipeline.process(name.replace(".txt", ".png"), img, mode=mode, text=text,
                                 known_names=(t["application"]["traveller"],))
            case.receipts.append(r)
        service.refresh(case)
        blocking_before = sum(i.severity == "blocking" for i in case.claim.issues)
        oracle = Oracle(t)
        for _ in range(6):                               # dialogue rounds
            open_q = questions.open_questions(case)
            if not open_q:
                break
            for q in open_q:
                oracle.answer(case, q)
            service.refresh(case)
        blocking_after = sum(i.severity == "blocking" for i in case.claim.issues)
        err = abs(case.claim.total - gold.claim.total)
        res.append({"trip": t["id"], "gold_total": gold.claim.total, "total": case.claim.total, "abs_err": round(err, 2),
                    "exact": err < 0.01, "questions": oracle.questions, "corrections": oracle.corrections,
                    "complete_before": blocking_before == 0, "complete_after": blocking_after == 0})
    return res


# ----------------------------------------------------------------- reporting
def code_hash() -> str:
    h = hashlib.sha256()
    for p in sorted((ROOT / "app").rglob("*.py")) + sorted((ROOT / "eval").glob("*.py")) + [ROOT / "config" / "rules.yaml"]:
        h.update(p.read_bytes())
    return h.hexdigest()[:12]


def env_info(modes) -> dict:
    try:
        tess = subprocess.run(["tesseract", "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    except Exception:
        tess = "unknown"
    return {"date": datetime.now().isoformat(timespec="seconds"), "python": platform.python_version(),
            "tesseract": tess, "ocr_preprocess": config.OCR_PREPROCESS, "llm_model": config.LLM_MODEL,
            "llm_available": llm.is_available(), "modes": modes, "code_hash": code_hash(),
            "mask_pii": config.MASK_PII}


def figures(summary, levels, modes, out: Path):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        return []
    files = []
    fig, ax = plt.subplots(figsize=(6, 3.6))
    for m in modes:
        xs = [lv for lv in levels if (lv, m) in summary]
        if not xs:
            continue
        ys = [100 * summary[(lv, m)]["acc"] for lv in xs]
        lo = [100 * summary[(lv, m)]["acc_ci"][0] for lv in xs]
        hi = [100 * summary[(lv, m)]["acc_ci"][1] for lv in xs]
        ax.plot(xs, ys, marker="o", label=m)
        ax.fill_between(xs, lo, hi, alpha=0.15)
    ax.set_xlabel("scan degradation level")
    ax.set_ylabel("field accuracy (%)")
    ax.set_xticks(levels)
    ax.set_ylim(0, 100)
    ax.grid(alpha=0.3)
    ax.legend(frameon=False)
    ax.set_title("Extraction accuracy vs. scan quality (95 % CI)")
    fig.tight_layout()
    fig.savefig(out / "fig_robustness.png", dpi=150)
    files.append("fig_robustness.png")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(4.2, 4))
    ax.plot([0, 1], [0, 1], "--", color="grey", lw=1)
    for m in modes:
        allbins = defaultdict(lambda: [0, 0.0, 0.0])
        for lv in levels:
            for b in summary.get((lv, m), {}).get("bins", []):
                a = allbins[b["bin"]]
                a[0] += b["n"]
                a[1] += b["n"] * b["mean_conf"]
                a[2] += b["n"] * b["accuracy"]
        pts = sorted((v[1] / v[0], v[2] / v[0]) for v in allbins.values() if v[0])
        if pts:
            ax.plot(*zip(*pts), marker="o", label=m)
    ax.set_xlabel("stated confidence")
    ax.set_ylabel("observed accuracy")
    ax.set_title("Reliability diagram")
    ax.legend(frameon=False)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out / "fig_reliability.png", dpi=150)
    files.append("fig_reliability.png")
    plt.close(fig)
    return files


def per_field(rows, level, mode):
    d = defaultdict(list)
    for r in rows:
        if r["level"] == level and r["mode"] == mode:
            d[r["field"]].append(1.0 if r["correct"] else 0.0)
    return {f: (mean(v), len(v)) for f, v in sorted(d.items())}


def write_report(out, env, args, summary, tests, e2e, figs, rows):
    L = ["# Experiment report", "",
         f"Generated {env['date']} · code `{env['code_hash']}` · seed {args.seed} · {args.trips} synthetic trips",
         f"Python {env['python']} · {env['tesseract']} · OCR pre-processing {'on' if env['ocr_preprocess'] else 'off'} · "
         f"LLM `{env['llm_model']}` {'available' if env['llm_available'] else 'NOT available'} · PII masking {'on' if env['mask_pii'] else 'off'}",
         "", "> Synthetic data only. The rule extractor was developed against these templates, so its accuracy",
         "> on clean renders is an upper bound, not a realistic estimate. Real anonymised real receipts are required",
         "> for real results. `mock` (if shown) is a stand-in for the LLM and says nothing about LLM quality.", ""]
    L += ["## E1 Extraction accuracy by scan quality", "",
          "| Mode | Level | Fields | Field accuracy % [95 % CI] | Receipt exact % [95 % CI] | s/receipt |", "|---|---|---|---|---|---|"]
    for (lv, m), s in sorted(summary.items(), key=lambda x: (x[0][1], x[0][0])):
        L.append(f"| {m} | {lv} | {s['n_fields']} | {fmt_ci(s['acc'], s['acc_ci'])} | {fmt_ci(s['exact'], s['exact_ci'])} | {s['sec']:.3f} |")
    if "fig_robustness.png" in figs:
        L += ["", "![robustness](fig_robustness.png)"]
    L += ["", "## E2 Paired comparison (exact McNemar test)", ""]
    if tests:
        L += ["| Level | A | B | A wrong, B right | A right, B wrong | p |", "|---|---|---|---|---|---|"]
        L += [f"| {t['level']} | {t['a']} | {t['b']} | {t['b01']} | {t['b10']} | {t['p']:.4f} |" for t in tests]
    else:
        L.append("Only one mode was run – no paired comparison. Start Ollama to compare rules_only / ai_only / hybrid.")
    L += ["", "## E3 Confidence quality", "",
          "Does a low confidence score actually mean a likely error? (UI flags fields below 0.6.)", "",
          "| Mode | Level | ECE ↓ | AUROC error detection ↑ | Error-flag recall ↑ | False-flag rate ↓ |", "|---|---|---|---|---|---|"]
    f = lambda x: "–" if x is None else f"{x:.3f}"
    for (lv, m), s in sorted(summary.items(), key=lambda x: (x[0][1], x[0][0])):
        L.append(f"| {m} | {lv} | {f(s['ece'])} | {f(s['auroc'])} | {f(s['flag_recall'])} | {f(s['false_flag'])} |")
    if "fig_reliability.png" in figs:
        L += ["", "![reliability](fig_reliability.png)"]
    L += ["", "## E4 End-to-end claims with a simulated traveller", "",
          "Receipts → extraction → questions answered by an oracle from ground truth → claim, compared with the claim",
          "computed from ground-truth receipts. Measures how far the pipeline + dialogue get to a correct claim and how",
          "much interaction it costs. It is a simulation, not evidence about real users.", "",
          "| Level | Mode | Claims | Total exact % [CI] | MAE € | Questions / claim | Corrections / claim | Complete before → after dialogue % |",
          "|---|---|---|---|---|---|---|---|"]
    for (lv, m), rs in e2e.items():
        ex = [1.0 if r["exact"] else 0.0 for r in rs]
        from eval.stats import bootstrap_ci
        L.append(f"| {lv} | {m} | {len(rs)} | {fmt_ci(mean(ex), bootstrap_ci(ex))} | {mean([r['abs_err'] for r in rs]):.2f} | "
                 f"{mean([r['questions'] for r in rs]):.1f} | {mean([r['corrections'] for r in rs]):.1f} | "
                 f"{100 * mean([r['complete_before'] for r in rs]):.0f} → {100 * mean([r['complete_after'] for r in rs]):.0f} |")
    L += ["", "## E5 Per-field accuracy (error analysis)", ""]
    for (lv, m) in sorted(summary):
        pf = per_field(rows, lv, m)
        L.append(f"**{m}, level {lv}:** " + ", ".join(f"{k} {100 * v[0]:.0f} % (n={v[1]})" for k, v in pf.items()))
        L.append("")
    L += ["## Reproduce", "", "```", f"python -m eval.experiments --trips {args.trips} --seed {args.seed} --levels "
          + " ".join(map(str, args.levels)) + " --modes " + " ".join(args.modes), "```"]
    (out / "REPORT.md").write_text("\n".join(L) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trips", type=int, default=30)
    ap.add_argument("--seed", type=int, default=2027)
    ap.add_argument("--levels", type=int, nargs="+", default=[0, 1, 2, 3])
    ap.add_argument("--modes", nargs="+", default=["rules_only", "hybrid", "ai_only"])
    ap.add_argument("--e2e-levels", type=int, nargs="+", default=None)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--out", default="eval/results")
    a = ap.parse_args()
    if a.quick:
        a.trips, a.levels = 8, [0, 2]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cache = out / "ocr_cache"
    cache.mkdir(exist_ok=True)
    have_llm = llm.is_available()
    modes = [m for m in a.modes if m in ("rules_only", "mock") or have_llm]
    skipped = [m for m in a.modes if m not in modes]
    if skipped:
        print(f"skipping {skipped}: Ollama not reachable at {config.OLLAMA_URL}")
    env = env_info(modes)
    trips = build_dataset(a.trips, a.seed)
    t0 = time.time()
    rows = run_extraction(trips, a.levels, modes, cache)
    summary = summarize_extraction(rows, a.levels, modes)
    tests = paired_tests(rows, a.levels, modes)
    e2e = {}
    for lv in (a.e2e_levels if a.e2e_levels is not None else [min(a.levels), max(a.levels)]):
        for m in modes:
            e2e[(lv, m)] = run_e2e(trips, lv, m, cache)
    figs = figures(summary, a.levels, modes, out)
    write_report(out, env, a, summary, tests, e2e, figs, rows)
    (out / "experiments.json").write_text(json.dumps({
        "env": env, "args": vars(a), "skipped_modes": skipped,
        "summary": {f"{k[1]}@{k[0]}": v for k, v in summary.items()}, "mcnemar": tests,
        "e2e": {f"{k[1]}@{k[0]}": v for k, v in e2e.items()}}, indent=2, default=str), encoding="utf-8")
    print((out / "REPORT.md").read_text(encoding="utf-8"))
    print(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
