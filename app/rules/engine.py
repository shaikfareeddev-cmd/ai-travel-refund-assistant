"""Deterministic reimbursement calculation.

No AI in here: the same case + the same rules file always give the same claim.
Every line carries the rule id and a plain-language explanation so the traveller
and HR can follow it. The engine never approves anything; it prepares a draft.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Optional

import yaml

from app import config
from app.models import Case, Category, Claim, ClaimLine, Issue, MealsIncluded
from app.timeline import active_receipts, trip_days


def load_rules(path: Optional[Path] = None) -> dict[str, Any]:
    with open(path or config.RULES_FILE, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _eur(x: float) -> float:
    return round(x + 1e-9, 2)


def provided_meals(case: Case, rules: dict) -> dict[date, MealsIncluded]:
    """Meals provided free of charge per day: user answers + hotel breakfast."""
    out: dict[date, MealsIncluded] = {}
    for iso, m in case.facts.meals_provided.items():
        out[date.fromisoformat(iso)] = m.model_copy()
    if rules["per_diem"].get("hotel_breakfast_counts_as_provided", True):
        for r in active_receipts(case):
            if r.category == Category.accommodation and r.meals_included.breakfast and r.start and r.end:
                d = r.start.date() + timedelta(1)
                while d <= r.end.date():
                    out.setdefault(d, MealsIncluded()).breakfast = True
                    d += timedelta(1)
    return out


def rates_for(rules: dict, day: date) -> dict:
    """Pick the per-diem amounts valid on `day` (rates list is newest first)."""
    pd = rules["per_diem"]
    if "rates" not in pd:
        return pd
    for r in sorted(pd["rates"], key=lambda r: r["valid_from"], reverse=True):
        if day >= date.fromisoformat(str(r["valid_from"])):
            return {**pd, **r}
    raise ValueError(f"No per-diem rates valid on {day}")


def per_diem_lines(case: Case, rules: dict) -> tuple[list[ClaimLine], list[Issue]]:
    f = case.facts
    pd = rules["per_diem"]
    lines: list[ClaimLine] = []
    issues: list[Issue] = []
    if not (f.departure_time and f.return_time):
        issues.append(Issue(severity="blocking", code="missing_times",
                            message="Departure and return times are needed to calculate the per diem."))
        return lines, issues
    if f.return_time < f.departure_time:
        issues.append(Issue(severity="blocking", code="times_inconsistent",
                            message="Return time is before departure time."))
        return lines, issues
    if f.private_extension is None:
        issues.append(Issue(severity="blocking", code="private_unclear",
                            message="It is unclear whether some trip days were private."))
    pd = rates_for(rules, f.departure_time.date())
    days = trip_days(case)
    private = set(f.private_days)
    meals = provided_meals(case, rules)
    sources = f.departure_sources + f.return_sources

    has_hotel = any(r.category == Category.accommodation for r in active_receipts(case))
    total_h = (f.return_time - f.departure_time).total_seconds() / 3600
    if len(days) == 2 and not has_hotel and total_h < 24:
        # one-day trip across midnight without an overnight stay: one partial allowance,
        # given to the calendar day with the longer absence (EStG one-day rule – confirm with HR)
        midnight = datetime.combine(days[1], datetime.min.time())
        h1 = (midnight - f.departure_time).total_seconds() / 3600
        h2 = (f.return_time - midnight).total_seconds() / 3600
        if total_h > pd["single_day_min_hours"]:
            d = days[0] if h1 >= h2 else days[1]
            plan = [(d, pd["partial_day"], "per_diem.single_day_midnight",
                     f"one-day trip over midnight without overnight stay, {total_h:.1f} h absent")]
        else:
            plan = []
            lines.append(ClaimLine(category="per_diem", description="Per diem", day=days[0], amount=0.0,
                                   rule_id="per_diem.single_day", sources=sources,
                                   explanation=f"one-day trip, {total_h:.1f} h absent – no per diem"))
    elif len(days) == 1:
        hours = total_h
        d = days[0]
        if hours > pd["single_day_min_hours"]:
            base, rid, why = pd["partial_day"], "per_diem.single_day", f"one-day trip, {hours:.1f} h absent (> {pd['single_day_min_hours']} h)"
        else:
            lines.append(ClaimLine(category="per_diem", description="Per diem", day=d, amount=0.0,
                                   rule_id="per_diem.single_day", sources=sources,
                                   explanation=f"one-day trip, {hours:.1f} h absent – no per diem (needs > {pd['single_day_min_hours']} h)"))
            return lines, issues
        plan = [(d, base, rid, why)]
    else:
        plan = []
        for i, d in enumerate(days):
            if d in private:
                lines.append(ClaimLine(category="per_diem", description="Per diem", day=d, amount=0.0,
                                       rule_id="per_diem.private_day", explanation="private day – no per diem"))
                continue
            if i == 0:
                plan.append((d, pd["partial_day"], "per_diem.travel_day", "departure day"))
            elif i == len(days) - 1:
                plan.append((d, pd["partial_day"], "per_diem.travel_day", "return day"))
            else:
                plan.append((d, pd["full_day"], "per_diem.full_day", "full day away"))

    for d, base, rid, why in plan:
        m = meals.get(d, MealsIncluded())
        deductions = []
        for meal in ("breakfast", "lunch", "dinner"):
            if getattr(m, meal):
                deductions.append((meal, pd["full_day"] * pd["meal_deduction_pct"][meal] / 100))
        ded = sum(x for _, x in deductions)
        amount = max(0.0, base - ded)
        expl = f"{why}: {base:.2f}"
        if deductions:
            expl += " − " + " − ".join(f"{x:.2f} ({meal} provided, {pd['meal_deduction_pct'][meal]}%)" for meal, x in deductions)
            if base - ded < 0:
                expl += " (capped at 0)"
        lines.append(ClaimLine(category="per_diem", description="Per diem", day=d, amount=_eur(amount),
                               rule_id=rid + (".meal_deduction" if deductions else ""), explanation=expl,
                               sources=sources))
    lines.sort(key=lambda l: l.day)
    return lines, issues


def receipt_lines(case: Case, rules: dict) -> tuple[list[ClaimLine], list[Issue]]:
    lines: list[ClaimLine] = []
    issues: list[Issue] = []
    acc = rules["accommodation"]
    private = set(case.facts.private_days)
    for r in active_receipts(case):
        label = r.vendor or r.filename
        if r.category == Category.transport and r.amount is None and r.distance_km:
            lines.append(mileage_line(r.distance_km, rules, [r.id]))
            continue
        if r.amount is None:
            issues.append(Issue(severity="blocking", code="missing_amount",
                                message=f"No amount found on '{r.filename}'.", sources=[r.id]))
            continue
        if r.currency != rules.get("currency", "EUR"):
            issues.append(Issue(severity="blocking", code="foreign_currency",
                                message=f"'{r.filename}' is in {r.currency}; HR must convert it.", sources=[r.id]))
            continue
        low = [k for k, e in r.evidence.items() if e.confidence < 0.6 and not k.startswith("_")]
        if low and not r.verified_by_traveller:
            issues.append(Issue(severity="warning", code="low_confidence",
                                message=f"Please check {', '.join(low)} on '{r.filename}'.", sources=[r.id]))
        if "_plausibility" in r.evidence:
            issues.append(Issue(severity="warning", code="implausible",
                                message=f"'{r.filename}': {r.evidence['_plausibility'].note}", sources=[r.id]))

        cat = r.category.value
        if cat in rules["reimburse_as_receipted"]:
            lines.append(ClaimLine(category=cat, description=label, day=r.start.date() if r.start else r.doc_date,
                                   amount=_eur(r.amount), rule_id=f"receipted.{cat}", explanation="reimbursed as on receipt", sources=[r.id]))
            if cat == "transport" and case.facts.private_extension:
                issues.append(Issue(severity="warning", code="transport_private_extension",
                                    message=f"Trip had private days: HR may limit '{label}' to the cost of the direct business trip.",
                                    sources=[r.id]))
        elif cat == "accommodation":
            nights = r.nights or ((r.end.date() - r.start.date()).days if r.start and r.end else None)
            if not nights:
                issues.append(Issue(severity="blocking", code="nights_unknown",
                                    message=f"Number of nights on '{r.filename}' unknown.", sources=[r.id]))
                continue
            per_night = r.amount / nights
            priv_nights = 0
            if r.start and private:
                priv_nights = sum(1 for i in range(nights) if (r.start.date() + timedelta(i)) in private)
            biz = nights - priv_nights
            reimb = min(per_night, acc["max_per_night_with_receipt"]) * biz
            expl = f"{nights} night(s) à {per_night:.2f}"
            if priv_nights:
                expl += f", {priv_nights} private night(s) excluded"
            if per_night > acc["max_per_night_with_receipt"]:
                expl += f", capped at {acc['max_per_night_with_receipt']:.2f}/night"
                issues.append(Issue(severity="warning", code="accommodation_over_cap",
                                    message=f"'{label}' costs {per_night:.2f}/night, above the cap. HR may accept a justification.",
                                    sources=[r.id]))
            lines.append(ClaimLine(category="accommodation", description=label, day=r.start.date() if r.start else r.doc_date,
                                   amount=_eur(reimb), rule_id="accommodation.receipted", explanation=expl, sources=[r.id]))
        elif cat == "meal":
            lines.append(ClaimLine(category="meal", description=label, day=r.doc_date, amount=0.0,
                                   rule_id="not_reimbursable.meal", explanation=rules["not_reimbursable"]["meal"],
                                   sources=[r.id]))
        else:
            issues.append(Issue(severity="warning", code="unknown_category",
                                message=f"'{r.filename}' could not be categorised – HR decides.", sources=[r.id]))
            lines.append(ClaimLine(category="other", description=label, day=r.doc_date, amount=_eur(r.amount),
                                   rule_id="other.manual_check", explanation="category unclear – needs HR decision",
                                   sources=[r.id]))
    return lines, issues


def mileage_line(km: float, rules: dict, sources: list[str]) -> ClaimLine:
    m = rules["mileage"]
    raw = km * m["rate_per_km"]
    amt = min(raw, m["max_total"])
    expl = f"{km:.0f} km × {m['rate_per_km']:.2f}"
    if raw > m["max_total"]:
        expl += f" = {raw:.2f}, capped at {m['max_total']:.2f}"
    return ClaimLine(category="mileage", description="Private car", amount=_eur(amt),
                     rule_id="mileage.private_car", explanation=expl, sources=sources)


def trip_checks(case: Case, rules: dict) -> list[Issue]:
    tc = rules.get("trip_checks", {})
    f, app = case.facts, case.application
    out: list[Issue] = []
    tol = timedelta(days=tc.get("approved_dates_tolerance_days", 1))
    if f.departure_time and abs(f.departure_time.date() - app.planned_start) > tol:
        out.append(Issue(severity="warning", code="start_differs_from_approval",
                         message=f"Trip started {f.departure_time:%d.%m.%Y}, approved start was {app.planned_start:%d.%m.%Y}."))
    if f.return_time and abs(f.return_time.date() - app.planned_end) > tol:
        out.append(Issue(severity="warning", code="end_differs_from_approval",
                         message=f"Trip ended {f.return_time:%d.%m.%Y}, approved end was {app.planned_end:%d.%m.%Y}."))
    if len(trip_days(case)) > tc.get("max_trip_days", 92):
        out.append(Issue(severity="warning", code="trip_too_long", message="Trip is longer than the maximum allowed."))
    return out


def calculate(case: Case, rules: Optional[dict] = None) -> Claim:
    rules = rules or load_rules()
    l1, i1 = per_diem_lines(case, rules)
    l2, i2 = receipt_lines(case, rules)
    lines = l1 + l2
    issues = i1 + i2
    if not any(r.category == Category.transport for r in active_receipts(case)):
        issues.append(Issue(severity="warning", code="no_transport_receipt",
                            message="No ticket found. If you travelled by car, HR needs the distance."))
    issues += trip_checks(case, rules)
    days = trip_days(case)
    share = round((len(days) - len(set(case.facts.private_days) & set(days))) / len(days), 3) if days else None
    claim = Claim(lines=lines, issues=issues, total=_eur(sum(l.amount for l in lines)),
                  professional_share=share, rules_version=str(rules.get("version", "")))
    _attach_citations(claim)
    case.claim = claim
    return claim


def _attach_citations(claim: Claim) -> None:
    """Link each claim line to the guideline section(s) its rule comes from (knowledge base)."""
    try:
        from app.kb.answer import citations_for_rule
    except Exception:
        return
    cache: dict[str, list] = {}
    for line in claim.lines:
        if line.rule_id not in cache:
            try:
                cache[line.rule_id] = citations_for_rule(line.rule_id)
            except Exception:
                cache[line.rule_id] = []
        line.citations = cache[line.rule_id]
