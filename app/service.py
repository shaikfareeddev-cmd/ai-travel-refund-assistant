"""Glue between pipeline, timeline, questions and rules."""
from __future__ import annotations

from typing import Optional

from app import privacy, questions
from app.extraction import pipeline
from app.models import Case
from app.rules import engine


def refresh(case: Case, rules: Optional[dict] = None) -> Case:
    questions.generate(case)          # also rebuilds timeline + facts
    engine.calculate(case, rules)
    return case


def known_names(case: Case) -> tuple[str, ...]:
    """Real traveller name for masking (resolved server-side from the separate pseudonym table)."""
    t = case.application.traveller
    real = privacy.reidentify(t) if t.startswith("P-") else t
    return tuple(n for n in (real,) if n)


def add_receipt(case: Case, filename: str, data: bytes, mode: Optional[str] = None, **kw) -> Case:
    r = pipeline.process(filename, data, mode=mode, known_names=known_names(case), **kw)
    case.receipts.append(r)
    case.log("system", "receipt_extracted", receipt=r.id, filename=filename, extractor=r.extractor)
    return refresh(case)


def handover_markdown(case: Case) -> str:
    """Structured summary for HR review."""
    a, c, f = case.application, case.claim, case.facts
    out = [f"# Travel expense claim – {a.traveller}",
           f"**Purpose:** {a.purpose}  ",
           f"**Destination:** {a.destination}  ",
           f"**Approved period:** {a.planned_start:%d.%m.%Y} – {a.planned_end:%d.%m.%Y}  ",
           f"**Actual:** {f.departure_time:%d.%m.%Y %H:%M} – {f.return_time:%d.%m.%Y %H:%M}  " if f.departure_time and f.return_time else "**Actual:** incomplete  ",
           f"**Private days:** {', '.join(d.strftime('%d.%m.') for d in f.private_days) or 'none'}  ",
           f"**Business share of trip days:** {c.professional_share:.0%}  " if c.professional_share is not None else "",
           f"**Status:** {case.status.value}  ",
           f"**Rules version:** {c.rules_version}", "",
           "> Draft prepared by the assistant. Not an approval – to be checked by HR.", "",
           "## Claim lines", "", "| Day | Category | Item | Amount € | Rule | Explanation |",
           "|---|---|---|---:|---|---|"]
    for l in c.lines:
        out.append(f"| {l.day:%d.%m.} | {l.category} | {l.description} | {l.amount:.2f} | `{l.rule_id}` | {l.explanation} |"
                   if l.day else f"| – | {l.category} | {l.description} | {l.amount:.2f} | `{l.rule_id}` | {l.explanation} |")
    out += [f"| | | **Total** | **{c.total:.2f}** | | |", "", "## Issues for HR"]
    out += [f"- **{i.severity}** ({i.code}): {i.message}" for i in c.issues] or ["- none"]
    out += ["", "## Receipts"]
    for r in case.receipts:
        low = [k for k, e in r.evidence.items() if e.confidence < 0.6 and not k.startswith("_")]
        pii = ", ".join(f"{k}×{v}" for k, v in r.pii_masked.items())
        out.append(f"- `{r.id}` {r.filename} – {r.category.value}, {r.amount if r.amount is not None else '?'} {r.currency}"
                   f"{' (EXCLUDED)' if r.excluded else ''}{' ✔ verified by traveller' if r.verified_by_traveller else ''}"
                   f"{' ⚠ low confidence: ' + ', '.join(low) if low else ''} [{r.extractor}]"
                   f"{' – masked personal data: ' + pii if pii else ''}")
    out += ["", "## Traveller answers"]
    out += [f"- {q.text} → **{q.answer}**" for q in case.questions if q.answer is not None] or ["- none"]
    return "\n".join(out)
