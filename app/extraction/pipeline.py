r"""Hybrid extraction pipeline  (core of part A).

    file -> text (OCR) -> LLM extraction ----\
                      \-> rule extraction ---+-> reconcile + ground + plausibility -> Receipt

Modes (compare them in eval/run_eval.py):
  rules_only : deterministic patterns only (baseline 1)
  ai_only    : LLM output taken as-is (baseline 2)
  hybrid     : LLM proposes, rules + grounding in the OCR text verify
  mock       : hybrid, but with a deterministic fake LLM (tests / demos only)
"""
from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import Any, Optional

from app import config, privacy
from app.extraction import llm, ocr, rule_based
from app.models import Category, FieldEvidence, MealsIncluded, Receipt

FIELDS = ["category", "vendor", "doc_date", "start", "end", "from_location", "to_location",
          "nights", "distance_km", "amount", "currency",
          "meals.breakfast", "meals.lunch", "meals.dinner"]


# ---------- normalisation ----------
def _to_date(v: Any) -> Optional[date]:
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _to_dt(v: Any) -> Optional[datetime]:
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v
    s = str(v)
    try:
        return datetime.fromisoformat(s if "T" in s or " " in s else s + "T00:00")
    except ValueError:
        return None


def _norm(field: str, v: Any) -> Any:
    if v is None:
        return None
    if field == "doc_date":
        return _to_date(v)
    if field in ("start", "end"):
        return _to_dt(v)
    if field in ("amount", "distance_km"):
        try:
            return round(float(v), 2)
        except (TypeError, ValueError):
            return None
    if field == "nights":
        try:
            return int(v)
        except (TypeError, ValueError):
            return None
    if field == "category":
        return v if v in Category._value2member_map_ else "other"
    if field == "currency":
        return str(v).upper()[:3]
    if isinstance(v, str):
        return v.strip() or None
    return v


def _llm_to_fields(d: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for f in FIELDS:
        key = f.split(".")[1] + "_included" if f.startswith("meals.") else f
        out[f] = _norm(f, d.get(key))
    return out


def _equal(field: str, a: Any, b: Any) -> bool:
    if a is None or b is None:
        return False
    if field in ("amount", "distance_km"):
        return abs(a - b) < 0.01
    if field in ("vendor", "from_location", "to_location"):
        a, b = str(a).lower(), str(b).lower()
        return a in b or b in a
    if field in ("start", "end"):
        # rules may only know the date (hotels) -> compare at the granularity both have
        if a.time() == datetime.min.time() or b.time() == datetime.min.time():
            return a.date() == b.date()
    return a == b


# ---------- grounding: is the value actually in the document? ----------
def _amount_variants(x: float) -> list[str]:
    s = f"{x:.2f}"
    whole, cents = s.split(".")
    de_thousands = f"{int(whole):,}".replace(",", ".")
    return [s, f"{whole},{cents}", f"{de_thousands},{cents}", f"{int(whole):,}.{cents}"]


def _date_variants(d: date) -> list[str]:
    return [d.isoformat(), d.strftime("%d.%m.%Y"), f"{d.day}.{d.month}.{d.year}", d.strftime("%d.%m.%y")]


def grounded(field: str, value: Any, text: str) -> Optional[bool]:
    """True/False if we can check the value against the text, None if not checkable."""
    if value is None:
        return None
    t = text.replace(" ", " ")
    if field in ("amount", "distance_km"):
        return any(v in t for v in _amount_variants(value)) or (
            float(value).is_integer() and re.search(rf"\b{int(value)}\b", t) is not None)
    if field == "doc_date":
        return any(v in t for v in _date_variants(value))
    if field in ("start", "end"):
        date_ok = any(v in t for v in _date_variants(value.date()))
        if value.time() == datetime.min.time():
            return date_ok
        return date_ok and value.strftime("%H:%M") in t
    if field in ("vendor", "from_location", "to_location"):
        return str(value).lower()[:12] in t.lower()
    return None


# ---------- plausibility ----------
def plausibility(fields: dict[str, Any]) -> list[str]:
    problems = []
    a = fields.get("amount")
    if a is not None and not (0 < a < 10000):
        problems.append("amount outside plausible range")
    s, e = fields.get("start"), fields.get("end")
    if s and e and e < s:
        problems.append("end before start")
    n = fields.get("nights")
    if n is not None and s and e and fields.get("category") == "accommodation":
        if (e.date() - s.date()).days != n:
            problems.append("nights do not match check-in/check-out")
    return problems


# ---------- reconciliation ----------
def reconcile(llm_f: dict[str, Any], rule_f: dict[str, dict], text: str) -> tuple[dict, dict[str, FieldEvidence]]:
    values: dict[str, Any] = {}
    ev: dict[str, FieldEvidence] = {}
    for f in FIELDS:
        lv = llm_f.get(f)
        rv = _norm(f, rule_f[f]["value"]) if f in rule_f else None
        snip = rule_f.get(f, {}).get("snippet")
        if lv is None and rv is None:
            continue
        if lv is not None and rv is not None:
            if _equal(f, lv, rv):
                # prefer the more precise value (e.g. datetime with time over date only)
                v = lv if f in ("start", "end") and lv.time() != datetime.min.time() else (rv if f in ("start", "end") else lv)
                values[f], ev[f] = v, FieldEvidence(source="llm+rules", confidence=0.95, snippet=snip)
            else:
                g_l, g_r = grounded(f, lv, text), grounded(f, rv, text)
                if g_l and not g_r:
                    values[f], ev[f] = lv, FieldEvidence(source="llm", confidence=0.7, snippet=snip,
                                                          note=f"rules found '{rv}', LLM value is in the document")
                else:
                    # rules are reproducible and tied to a snippet -> take them, but flag
                    values[f], ev[f] = rv, FieldEvidence(source="rules", confidence=0.5, snippet=snip,
                                                          note=f"LLM suggested '{lv}' - please confirm")
            continue
        if lv is not None:
            g = grounded(f, lv, text)
            if g is False:
                values[f], ev[f] = lv, FieldEvidence(source="llm", confidence=0.35,
                                                      note="value not found in document text - please confirm")
            else:
                values[f], ev[f] = lv, FieldEvidence(source="llm", confidence=0.8 if g else 0.65)
        else:
            values[f], ev[f] = rv, FieldEvidence(source="rules", confidence=0.75, snippet=snip)
    for p in plausibility(values):
        ev.setdefault("_plausibility", FieldEvidence(source="rules", confidence=0.0, note=p))
        ev["_plausibility"].note = "; ".join(filter(None, {ev["_plausibility"].note, p}))
    return values, ev


def _build_receipt(filename: str, text: str, values: dict, ev: dict, extractor: str) -> Receipt:
    meals = MealsIncluded(**{m: values.get(f"meals.{m}") for m in ("breakfast", "lunch", "dinner")})
    kw = {k: v for k, v in values.items() if not k.startswith("meals.") and v is not None}
    return Receipt(filename=filename, raw_text=text, extractor=extractor, evidence=ev,
                   meals_included=meals, **kw)


Extractor = Callable[..., dict]


def process(filename: str, data: bytes, mode: Optional[str] = None,
            llm_fn: Optional[Extractor] = None, text: Optional[str] = None,
            known_names: tuple[str, ...] = ()) -> Receipt:
    text = text if text is not None else ocr.extract_text(filename, data)
    pii: dict[str, int] = {}
    if config.MASK_PII:
        # data minimisation: personal data never reaches the LLM, rules, storage or UI
        text, pii = privacy.mask_text(text, known_names)
        filename = privacy.mask_filename(filename, known_names)
    r = _process(filename, data, mode, llm_fn, text)
    r.pii_masked = pii
    return r


def _process(filename, data, mode, llm_fn, text) -> Receipt:
    mode = mode or config.EXTRACTION_MODE
    # an image cannot be masked -> with masking on, the vision model is not used
    image = data if (Path(filename).suffix.lower() in ocr.IMAGE_EXT and not config.MASK_PII) else None
    rule_f = rule_based.extract(text)

    if mode == "rules_only":
        values = {f: _norm(f, v["value"]) for f, v in rule_f.items()}
        ev = {f: FieldEvidence(source="rules", confidence=0.75, snippet=v["snippet"]) for f, v in rule_f.items()}
        return _build_receipt(filename, text, values, ev, "rules")

    fn = llm_fn or (llm.mock_extract if mode == "mock" else llm.extract)
    try:
        llm_f = _llm_to_fields(fn(text, image=image))
    except llm.LLMUnavailable as e:
        if mode == "ai_only":
            raise
        # graceful degradation: fall back to rules, mark low confidence
        values = {f: _norm(f, v["value"]) for f, v in rule_f.items()}
        ev = {f: FieldEvidence(source="rules", confidence=0.6, snippet=v["snippet"],
                               note="LLM unavailable - rules only") for f, v in rule_f.items()}
        return _build_receipt(filename, text, values, ev, f"rules (LLM unavailable: {e.__class__.__name__})")

    if mode == "ai_only":
        values = {f: v for f, v in llm_f.items() if v is not None}
        ev = {f: FieldEvidence(source="llm", confidence=0.7) for f in values}
        return _build_receipt(filename, text, values, ev, "llm")

    values, ev = reconcile(llm_f, rule_f, text)
    return _build_receipt(filename, text, values, ev, "hybrid-mock" if mode == "mock" else "hybrid")
