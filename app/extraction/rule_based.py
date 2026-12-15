"""Deterministic, pattern-based extraction.

Used (a) as a cross-check for LLM output in hybrid mode and (b) as the
rules-only baseline. Every value is returned together with the text snippet
that produced it, so results are reproducible and traceable.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any, Optional

NUM = r"\d{1,3}(?:[.\s]\d{3})*(?:[.,]\d{2})|\d+[.,]\d{2}"
DATE_RE = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b|\b(\d{4})-(\d{2})-(\d{2})\b")
TIME_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")

CATEGORY_KEYWORDS = [
    ("accommodation", r"hotel|übernachtung|uebernachtung|zimmer|room|check-?in|anreise|accommodation|pension|hostel"),
    ("registration", r"teilnahmegebühr|teilnahmegebuehr|tagungsgebühr|registration|conference fee|anmeldegebühr"),
    ("local_transport", r"taxi|nahverkehr|transit|tageskarte|u-bahn|einzelfahrschein|city ?ticket"),
    ("transport", r"\bbahn\b|fernverkehr|railway|fahrkarte|hinfahrt|r(?:ü|ue)ckfahrt|abfahrt|ankunft|\bice\b|\bic\b|ticket|flug|flight|airline|boarding|kilometer|\bkm\b|pkw"),
    ("meal", r"restaurant|bewirtung|speisen|getränke|cafe|café|bistro|imbiss"),
]

TOTAL_LABELS = r"(?:gesamtbetrag|gesamt|summe|total|endbetrag|zu zahlen|betrag|preis|amount due|grand total)"


def parse_amount(s: str) -> float:
    s = s.replace(" ", "").replace(" ", "")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    return float(s)


def _dates(text: str) -> list[tuple[date, str]]:
    out = []
    for m in DATE_RE.finditer(text):
        try:
            if m.group(1):
                d = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            else:
                d = date(int(m.group(4)), int(m.group(5)), int(m.group(6)))
            out.append((d, m.group(0)))
        except ValueError:
            continue
    return out


def _line_with(text: str, pattern: str) -> Optional[str]:
    for line in text.splitlines():
        if re.search(pattern, line, re.I):
            return line.strip()
    return None


def _datetime_on_line(line: str, fallback: Optional[date]) -> Optional[datetime]:
    ds = _dates(line)
    t = TIME_RE.search(line)
    d = ds[0][0] if ds else fallback
    if d and t:
        return datetime(d.year, d.month, d.day, int(t.group(1)), int(t.group(2)))
    return None


def extract(text: str) -> dict[str, Any]:
    """Return {field: {"value": ..., "snippet": ...}} for fields found."""
    res: dict[str, dict[str, Any]] = {}
    low = text.lower()

    def put(field: str, value: Any, snippet: Optional[str]) -> None:
        if value is not None:
            res[field] = {"value": value, "snippet": snippet}

    # category: first matching keyword group in priority order
    for cat, pat in CATEGORY_KEYWORDS:
        m = re.search(pat, low)
        if m:
            put("category", cat, m.group(0))
            break

    # vendor: first non-empty line is usually the merchant name
    first = next((l.strip() for l in text.splitlines() if l.strip()), None)
    put("vendor", first, first)

    # amount: labelled total first, else largest amount in the document
    m = None
    for m_ in re.finditer(TOTAL_LABELS + r"[^\d\n]{0,25}(" + NUM + r")", text, re.I):
        m = m_  # last labelled total wins (sub-totals usually come first)
    if m:
        put("amount", parse_amount(m.group(1)), m.group(0).strip())
    else:
        amounts = [(parse_amount(a.group(0)), a.group(0)) for a in re.finditer(NUM, text)]
        if amounts:
            v, snip = max(amounts)
            put("amount", v, snip)

    if re.search(r"\busd\b|\$", low):
        put("currency", "USD", "USD")
    elif re.search(r"\bchf\b", low):
        put("currency", "CHF", "CHF")
    elif re.search(r"€|eur", low):
        put("currency", "EUR", "EUR")

    dates = _dates(text)
    doc_date = None
    dl = _line_with(text, r"(rechnungsdatum|datum|date|ausgestellt)\b")
    if dl and _dates(dl):
        doc_date = _dates(dl)[0]
    elif dates:
        doc_date = dates[0]
    if doc_date:
        put("doc_date", doc_date[0], doc_date[1])
    base = doc_date[0] if doc_date else None
    # tickets: the travel date is not the issue date
    tl = _line_with(text, r"(hinfahrt|rückfahrt|rueckfahrt|reisedatum|fahrt am|travel date|datum:)")
    if tl and _dates(tl):
        base = _dates(tl)[0][0]

    # transport: "ab HH:MM <place>" / "an HH:MM <place>", or "Abfahrt"/"Ankunft"
    dep = _line_with(text, r"^\s*(abfahrt|departure|dep\.?|ab)\b")
    arr = _line_with(text, r"^\s*(ankunft|arrival|arr\.?|an)\b")
    if dep:
        put("start", _datetime_on_line(dep, base), dep)
        loc = re.sub(r"^\s*(abfahrt|departure|dep\.?|ab)\s*[:]?\s*(\d{1,2}\.\d{1,2}\.\d{4})?\s*(\d{1,2}:\d{2})?\s*", "", dep, flags=re.I).strip()
        put("from_location", loc or None, dep)
    if arr:
        put("end", _datetime_on_line(arr, base), arr)
        loc = re.sub(r"^\s*(ankunft|arrival|arr\.?|an)\s*[:]?\s*(\d{1,2}\.\d{1,2}\.\d{4})?\s*(\d{1,2}:\d{2})?\s*", "", arr, flags=re.I).strip()
        put("to_location", loc or None, arr)
    for key, pat in (("from_location", r"^\s*von\s*:\s*(.+)$"), ("to_location", r"^\s*nach\s*:\s*(.+)$")):
        m = re.search(pat, text, re.I | re.M)
        if m and key not in res:
            put(key, m.group(1).strip(), m.group(0).strip())

    # overnight connection: arrival time earlier than departure on the same date
    if "start" in res and "end" in res and res["start"]["value"] and res["end"]["value"]:
        if res["end"]["value"] < res["start"]["value"] and res["end"]["value"].date() == res["start"]["value"].date():
            from datetime import timedelta
            res["end"]["value"] = res["end"]["value"] + timedelta(days=1)

    # accommodation: check-in / check-out dates, nights
    ci = _line_with(text, r"(anreise|check-?in|arrival date)")
    co = _line_with(text, r"(abreise|check-?out|departure date)")
    if ci and _dates(ci):
        d = _dates(ci)[0][0]
        put("start", _datetime_on_line(ci, d) or datetime(d.year, d.month, d.day), ci)
    if co and _dates(co):
        d = _dates(co)[0][0]
        put("end", _datetime_on_line(co, d) or datetime(d.year, d.month, d.day), co)
    m = re.search(r"(\d+)\s*(nächte|naechte|nacht|nights?|übernachtungen)", low)
    if m:
        put("nights", int(m.group(1)), m.group(0))
    elif res.get("category", {}).get("value") == "accommodation" and "start" in res and "end" in res:
        n = (res["end"]["value"].date() - res["start"]["value"].date()).days
        if n > 0:
            put("nights", n, "derived from check-in/check-out")

    m = re.search(r"(\d+(?:[.,]\d+)?)\s*km\b", low)
    if m:
        put("distance_km", parse_amount(m.group(1)) if "," in m.group(1) or "." in m.group(1) else float(m.group(1)), m.group(0))

    # meals
    if re.search(r"(inkl\.?|inklusive|incl\.?|including|mit)\s*frühstück|breakfast included|frühstück inklusive|incl\.? breakfast", low):
        put("meals.breakfast", True, _line_with(text, r"frühstück|breakfast"))
    elif re.search(r"(ohne|exkl\.?|excl\.?|without)\s*(frühstück|breakfast)|room only|nur übernachtung", low):
        put("meals.breakfast", False, _line_with(text, r"frühstück|breakfast|room only|nur übernachtung"))
    elif re.search(r"frühstück\s+\d|breakfast\s+\d", low):
        # breakfast billed as a separate line -> it was provided (and paid via hotel bill)
        put("meals.breakfast", True, _line_with(text, r"frühstück|breakfast"))
    for meal, pat in (("lunch", r"mittagessen|lunch"), ("dinner", r"abendessen|dinner")):
        if re.search(rf"({pat})\s*(inkl|inklusive|included|provided|wird gestellt)", low):
            put(f"meals.{meal}", True, _line_with(text, pat))

    return res
