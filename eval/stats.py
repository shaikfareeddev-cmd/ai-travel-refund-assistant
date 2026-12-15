"""Statistics helpers for the experiments (no SciPy needed).

- bootstrap_ci: percentile bootstrap confidence interval of a mean (Efron & Tibshirani 1993)
- mcnemar: exact McNemar test for paired binary outcomes, e.g. two extraction modes judged on
  the same fields (McNemar 1947; exact binomial version for small discordant counts)
- calibration: reliability bins + Expected Calibration Error (Guo et al. 2017) for the
  per-field confidence scores
"""
from __future__ import annotations

import math
import random
from collections.abc import Sequence


def mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs) if xs else float("nan")


def bootstrap_ci(xs: Sequence[float], n: int = 2000, alpha: float = 0.05, seed: int = 0) -> tuple[float, float]:
    if not xs:
        return (float("nan"), float("nan"))
    rng = random.Random(seed)
    k = len(xs)
    means = sorted(mean([xs[rng.randrange(k)] for _ in range(k)]) for _ in range(n))
    return means[int(n * alpha / 2)], means[int(n * (1 - alpha / 2)) - 1]


def bootstrap_ci_grouped(groups: Sequence[Sequence[float]], n: int = 2000, alpha: float = 0.05, seed: int = 0):
    """Cluster bootstrap: resample whole groups (e.g. receipts or trips) because fields of the
    same document are not independent."""
    if not groups:
        return (float("nan"), float("nan"))
    rng = random.Random(seed)
    k = len(groups)
    stats = []
    for _ in range(n):
        sample = [x for _ in range(k) for x in groups[rng.randrange(k)]]
        stats.append(mean(sample))
    stats.sort()
    return stats[int(n * alpha / 2)], stats[int(n * (1 - alpha / 2)) - 1]


def mcnemar(a: Sequence[bool], b: Sequence[bool]) -> dict:
    """Paired comparison. b01 = A wrong & B right, b10 = A right & B wrong. Two-sided exact p."""
    assert len(a) == len(b)
    b01 = sum(1 for x, y in zip(a, b) if not x and y)
    b10 = sum(1 for x, y in zip(a, b) if x and not y)
    nd = b01 + b10
    if nd == 0:
        return {"b01": 0, "b10": 0, "p": 1.0}
    k = min(b01, b10)
    p = sum(math.comb(nd, i) for i in range(k + 1)) / 2 ** nd * 2
    return {"b01": b01, "b10": b10, "p": min(1.0, p)}


def calibration(conf: Sequence[float], correct: Sequence[bool], bins: int = 10) -> dict:
    edges = [i / bins for i in range(bins + 1)]
    rows, ece, n = [], 0.0, len(conf)
    for lo, hi in zip(edges, edges[1:]):
        idx = [i for i, c in enumerate(conf) if (lo <= c < hi) or (hi == 1.0 and c == 1.0)]
        if not idx:
            continue
        acc = mean([1.0 if correct[i] else 0.0 for i in idx])
        cm = mean([conf[i] for i in idx])
        ece += len(idx) / n * abs(acc - cm)
        rows.append({"bin": f"{lo:.1f}-{hi:.1f}", "n": len(idx), "mean_conf": round(cm, 3), "accuracy": round(acc, 3)})
    return {"ece": round(ece, 4) if n else None, "bins": rows}


def fmt_ci(m: float, ci: tuple[float, float], pct: bool = True) -> str:
    if math.isnan(m):
        return "–"
    f = (lambda x: f"{100 * x:.1f}") if pct else (lambda x: f"{x:.3f}")
    return f"{f(m)} [{f(ci[0])}, {f(ci[1])}]"
