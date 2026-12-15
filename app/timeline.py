"""Reconstruct the trip from receipts + application.

Produces (1) TripFacts used by the rules engine and (2) a human-readable,
editable timeline in which every event links to its source receipts.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from app.models import Case, Category, EventKind, TimelineEvent

TRAVEL = {Category.transport}


def _days(a: date, b: date) -> list[date]:
    return [a + timedelta(d) for d in range((b - a).days + 1)]


def active_receipts(case: Case):
    return [r for r in case.receipts if not r.excluded]


def derive_facts(case: Case) -> None:
    f = case.facts
    legs = sorted([r for r in active_receipts(case) if r.category in TRAVEL and r.start],
                  key=lambda r: r.start)
    if legs and "departure_time" not in f.locked:
        f.departure_time = legs[0].start
        f.departure_sources = [legs[0].id]
    if "return_time" not in f.locked:
        if len(legs) >= 2:
            last = max(legs, key=lambda r: r.end or r.start)
            f.return_time = last.end or last.start
            f.return_sources = [last.id]
        else:
            # only an outbound ticket (or none): return unknown -> will be asked
            f.return_time, f.return_sources = None, []
    if not legs and "departure_time" not in f.locked:
        f.departure_time, f.departure_sources = None, []

    # private extension candidates: trip days outside the approved period
    if "private_extension" not in f.locked:
        cand = private_day_candidates(case)
        if case.application.private_extension_declared:
            f.private_extension = True
        elif not cand:
            f.private_extension = False
            f.private_days = []
        else:
            f.private_extension = None   # unknown -> question


def trip_days(case: Case) -> list[date]:
    f = case.facts
    if f.departure_time and f.return_time and f.return_time >= f.departure_time:
        return _days(f.departure_time.date(), f.return_time.date())
    return []


def private_day_candidates(case: Case) -> list[date]:
    app = case.application
    days = set(trip_days(case))
    for r in active_receipts(case):
        if r.category == Category.accommodation and r.start and r.end:
            days.update(_days(r.start.date(), r.end.date()))
    # one travel day before/after the approved period is normal
    lo, hi = app.planned_start - timedelta(1), app.planned_end + timedelta(1)
    out = sorted(d for d in days if d < app.planned_start or d > app.planned_end)
    # keep only days that are clearly beyond the normal travel day
    return [d for d in out if d < lo or d > hi or _hotel_night_on(case, d)]


def _hotel_night_on(case: Case, d: date) -> bool:
    """True if a hotel night outside the approved period covers day d (night d -> d+1)."""
    app = case.application
    for r in active_receipts(case):
        if r.category == Category.accommodation and r.start and r.end:
            if r.start.date() <= d < r.end.date() and (d < app.planned_start - timedelta(1) or d >= app.planned_end):
                return True
    return False


def build_timeline(case: Case) -> list[TimelineEvent]:
    derive_facts(case)
    f, app = case.facts, case.application
    ev: list[TimelineEvent] = []
    if f.departure_time:
        ev.append(TimelineEvent(kind=EventKind.departure, start=f.departure_time,
                                description="Trip starts (leaving home/office)",
                                sources=f.departure_sources,
                                origin="user" if "departure_time" in f.locked else "derived"))
    for r in sorted(active_receipts(case), key=lambda r: (r.start or datetime.combine(r.doc_date or date.max, datetime.min.time()))):
        if r.category in TRAVEL and r.start:
            route = " → ".join(filter(None, [r.from_location, r.to_location])) or (r.vendor or "Travel")
            ev.append(TimelineEvent(kind=EventKind.arrival if r.end else EventKind.departure,
                                    start=r.start, end=r.end, location=r.to_location,
                                    description=f"Travel: {route}", sources=[r.id]))
        elif r.category == Category.accommodation and r.start:
            b = {True: "breakfast included", False: "no breakfast", None: "breakfast unknown"}[r.meals_included.breakfast]
            ev.append(TimelineEvent(kind=EventKind.stay, start=r.start, end=r.end, location=r.vendor,
                                    description=f"Hotel: {r.vendor or 'accommodation'} ({r.nights or '?'} nights, {b})",
                                    sources=[r.id]))
        else:
            when = r.start or (datetime.combine(r.doc_date, datetime.min.time()) if r.doc_date else None)
            if when:
                ev.append(TimelineEvent(kind=EventKind.expense, start=when,
                                        description=f"{r.category.value.replace('_', ' ').title()}: {r.vendor or r.filename}"
                                                    + (f" – {r.amount:.2f} {r.currency}" if r.amount is not None else ""),
                                        sources=[r.id]))
    ev.append(TimelineEvent(kind=EventKind.business, start=datetime.combine(app.planned_start, datetime.min.time()),
                            end=datetime.combine(app.planned_end, datetime.max.time().replace(microsecond=0)),
                            location=app.destination, description=f"Approved business period: {app.purpose}",
                            origin="application"))
    for d in f.private_days:
        ev.append(TimelineEvent(kind=EventKind.private, start=datetime.combine(d, datetime.min.time()),
                                description="Private day (no per diem, no hotel reimbursement)", origin="user"))
    if f.return_time:
        ev.append(TimelineEvent(kind=EventKind.arrival, start=f.return_time,
                                description="Trip ends (back home/office)", sources=f.return_sources,
                                origin="user" if "return_time" in f.locked else "derived"))
    ev.sort(key=lambda e: e.start)
    case.timeline = ev
    return ev
