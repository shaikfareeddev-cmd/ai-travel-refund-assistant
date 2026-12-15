"""Targeted clarification questions  (core of the dialogue design).

Principle: ask ONLY what the calculation needs and the documents don't say.
Each question has a stable `code` + `key`, so answered questions are kept when
the list is regenerated, and a `reason` shown to the traveller.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from app.models import Case, Category, MealsIncluded, Question
from app.timeline import active_receipts, build_timeline, private_day_candidates, trip_days

FIELD_LABELS = {"amount": "total amount", "doc_date": "date", "start": "start / departure",
                "end": "end / arrival", "vendor": "issuer", "nights": "number of nights",
                "category": "type of expense", "to_location": "destination", "from_location": "origin"}


def _key(q: Question) -> str:
    return q.code + "|" + "|".join(f"{k}={v}" for k, v in sorted(q.target.items()))


def generate(case: Case) -> list[Question]:
    build_timeline(case)
    f = case.facts
    qs: list[Question] = []

    # 1. receipts the traveller might have attached by mistake
    if f.departure_time or case.application:
        lo = (f.departure_time.date() if f.departure_time else case.application.planned_start) - timedelta(2)
        hi = (f.return_time.date() if f.return_time else case.application.planned_end) + timedelta(2)
        for r in case.receipts:
            d = (r.start.date() if r.start else r.doc_date)
            if d and not (lo <= d <= hi) and r.category not in (Category.transport, Category.registration):
                qs.append(Question(code="receipt_outside_trip", kind="choice",
                                   text=f"'{r.filename}' is dated {d:%d.%m.%Y}, outside the trip. Does it belong to this trip?",
                                   options=["Yes, it belongs to this trip", "No, remove it"],
                                   target={"receipt": r.id},
                                   reason="Receipts outside the travel period need a reason or are excluded."))

    # 2. times
    if not f.departure_time:
        qs.append(Question(code="departure_time", kind="datetime",
                           text="When did you leave home or your office to start the trip?",
                           reason="No departure time on the tickets; needed for the per diem."))
    if not f.return_time:
        qs.append(Question(code="return_time", kind="datetime",
                           text="When did you get back home or to your office?",
                           reason="No return ticket found; needed for the per diem."))

    # 3. receipt fields we are unsure about
    for r in active_receipts(case):
        if r.verified_by_traveller:
            continue
        if r.amount is None and not (r.category == Category.transport and r.distance_km):
            qs.append(Question(code="receipt_field", kind="number", text=f"What is the total amount on '{r.filename}'?",
                               target={"receipt": r.id, "field": "amount"},
                               reason="We could not read a total on this document."))
        for field, ev in r.evidence.items():
            if field.startswith("_") or field.startswith("meals.") or ev.confidence >= 0.6:
                continue
            val = getattr(r, field, None)
            shown = val.strftime("%d.%m.%Y %H:%M") if isinstance(val, datetime) else (
                val.strftime("%d.%m.%Y") if isinstance(val, date) else val)
            kind = "datetime" if field in ("start", "end") else "date" if field == "doc_date" else (
                "number" if field in ("amount", "nights", "distance_km") else "text")
            qs.append(Question(code="receipt_field", kind=kind,
                               text=f"Please check the {FIELD_LABELS.get(field, field)} of '{r.filename}'. We read: {shown}",
                               options=[str(shown)], target={"receipt": r.id, "field": field},
                               reason=ev.note or "Low confidence in the automatic reading."))

        # 4. hotel breakfast
        if r.category == Category.accommodation and r.meals_included.breakfast is None:
            qs.append(Question(code="hotel_breakfast", kind="boolean",
                               text=f"Was breakfast included in your stay at {r.vendor or r.filename}?",
                               options=["Yes", "No"], target={"receipt": r.id},
                               reason="Breakfast paid with the room reduces the per diem by 20 %."))

    # 5. private extension
    cand = private_day_candidates(case)
    if f.private_extension is None and cand:
        qs.append(Question(code="private_extension", kind="multi",
                           text="Your trip runs beyond the approved period. Which of these days were private?",
                           options=[d.isoformat() for d in cand] + ["None – all were business days"],
                           reason="Private days get no per diem or hotel reimbursement."))

    # 6. free meals at the event (once per trip)
    days = [d for d in trip_days(case) if d not in set(f.private_days)]
    if days:
        qs.append(Question(code="meals_provided", kind="meals",
                           text="Were any meals provided free of charge (e.g. at the conference or by hosts)? Tick them.",
                           options=[d.isoformat() for d in days],
                           reason="Free meals reduce the per diem (breakfast 20 %, lunch/dinner 40 %)."))

    # keep earlier answers
    old = {_key(q): q for q in case.questions}
    for q in qs:
        if _key(q) in old and old[_key(q)].answer is not None:
            q.id, q.answer = old[_key(q)].id, old[_key(q)].answer
        elif _key(q) in old:
            q.id = old[_key(q)].id
    # answered questions whose gap is now closed stay visible (transparency, HR handover)
    new_keys = {_key(q) for q in qs}
    kept = [q for k, q in old.items() if k not in new_keys and q.answer is not None]
    case.questions = kept + qs
    return case.questions


def open_questions(case: Case) -> list[Question]:
    return [q for q in case.questions if q.answer is None]


def _parse_dt(v: Any) -> datetime:
    return v if isinstance(v, datetime) else datetime.fromisoformat(str(v))


def apply_answer(case: Case, qid: str, answer: Any, actor: str = "traveller") -> None:
    q = next(q for q in case.questions if q.id == qid)
    q.answer = answer
    f = case.facts
    if q.code == "departure_time":
        f.departure_time = _parse_dt(answer)
        f.locked.append("departure_time")
    elif q.code == "return_time":
        f.return_time = _parse_dt(answer)
        f.locked.append("return_time")
    elif q.code == "receipt_outside_trip":
        case.receipt(q.target["receipt"]).excluded = str(answer).lower().startswith("no")
    elif q.code == "hotel_breakfast":
        case.receipt(q.target["receipt"]).meals_included.breakfast = answer in (True, "Yes", "yes", "true")
    elif q.code == "receipt_field":
        set_receipt_field(case, q.target["receipt"], q.target["field"], answer, actor)
    elif q.code == "private_extension":
        picked = answer if isinstance(answer, list) else [answer]
        days = [date.fromisoformat(x) for x in picked if x and x[0].isdigit()]
        f.private_days = days
        f.private_extension = bool(days)
        f.locked.append("private_extension")
    elif q.code == "meals_provided":
        # answer: {"2026-03-11": {"lunch": true}, ...} or {} for none
        f.meals_provided = {d: MealsIncluded(**m) for d, m in (answer or {}).items()}
    case.log(actor, "answered", code=q.code, answer=answer)


def set_receipt_field(case: Case, rid: str, field: str, value: Any, actor: str = "traveller") -> None:
    from app.extraction.pipeline import _norm
    from app.models import FieldEvidence
    r = case.receipt(rid)
    old = getattr(r, field, None)
    v = _norm(field, value)
    if field == "category":
        v = Category(v)
    setattr(r, field, v)
    r.evidence[field] = FieldEvidence(source="user", confidence=1.0, note=f"set by {actor} (was: {old})")
    case.log(actor, "edited_field", receipt=rid, field=field, old=str(old), new=str(v))
