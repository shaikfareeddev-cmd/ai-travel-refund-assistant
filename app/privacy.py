"""GDPR-oriented data protection helpers.

Implements, for the prototype:
- Data minimisation (Art. 5(1)(c), Art. 25 "privacy by design"): personal data that the
  calculation does not need is masked in the OCR text BEFORE it reaches the LLM, the
  rule extractor, storage, the UI or the HR handover. Original uploads are never stored.
- Pseudonymisation (Art. 4(5), Art. 32): the traveller's name is replaced by a keyed
  pseudonym in the case file; the name <-> pseudonym table is kept separately.
- Storage limitation (Art. 5(1)(e)): retention purge (see app/retention.py).
- Rights of the data subject: export (Art. 15/20) and erasure (Art. 17) endpoints in main.py.

Important: pseudonymised data is still personal data under GDPR (Recital 26). This is a
technical measure, not anonymisation, and does not replace the review by the organisation's data
protection officer (DPIA, record of processing).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import threading
from collections import Counter
from collections.abc import Iterable

from app import config

_lock = threading.Lock()

# ---------------------------------------------------------------- masking patterns
# Order matters: specific identifiers first, so their digits are not caught by later patterns.
PATTERNS: list[tuple[str, re.Pattern]] = [
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
    ("IBAN", re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){3,7}(?:[ ]?[A-Z0-9]{1,3})?\b")),
    ("DOB", re.compile(r"(?i)\b(geb\.?|geboren(?: am)?|geburtsdatum|date of birth|dob)\s*:?\s*\d{1,2}\.\d{1,2}\.\d{2,4}")),
    ("ID", re.compile(r"(?i)\b((?:bahn|rail) ?card(?:[- ]?nr\.?| nummer| no\.?)?|kunden(?:nummer|-?nr\.?)|customer (?:no|number)|"
                      r"ausweis(?:nummer|-?nr\.?)?|personalausweis|pass(?:nummer|port no)|"
                      r"personalnummer|personal-?nr\.?|steuer-?id|vielflieger(?:nummer)?|frequent flyer(?: no)?)"
                      r"\s*[:.]?\s*(?-i:[A-Z0-9]*\d[A-Z0-9]*(?:[ -][A-Z0-9]*\d[A-Z0-9]*)*)")),
    ("PHONE", re.compile(r"(?i)(?:\b(?:tel(?:efon)?|phone|mobil|handy|fax)\.?\s*:?\s*|(?<![\w])\+)\d[\d /()-]{6,}\d")),
    ("STREET", re.compile(r"(?i)\b[A-ZÄÖÜ][\wäöüß-]*(?:straße|strasse|str\.|weg|allee|platz|gasse|ring|damm|ufer|chaussee)"
                          r"\s+\d+\s?[a-z]?\b")),
]
CARD_RE = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")
NAME_CONTEXT = re.compile(r"(?im)^(\s*(?:gast|guest|name|reisende[rn]?|traveller|passenger|fahrgast|"
                          r"rechnungsempfänger|inhaber(?:in)?|herr|frau)\s*[:.]?\s+)([A-ZÄÖÜ][^\n,;]{1,60})$")
SALUTATION = re.compile(r"\b(Herr|Frau|Mr\.?|Ms\.?|Mrs\.?|Dr\.)\s+((?:Dr\.\s+)?[A-ZÄÖÜ][\wäöüß-]+(?:\s+[A-ZÄÖÜ][\wäöüß-]+)?)")


def _luhn_ok(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
        alt = not alt
    return total % 10 == 0


def mask_text(text: str, known_names: Iterable[str] = ()) -> tuple[str, dict[str, int]]:
    """Replace personal data with [TYPE] placeholders. Returns (masked_text, counts)."""
    counts: Counter = Counter()

    def sub(label: str, pattern: re.Pattern, s: str) -> str:
        def rep(m: re.Match) -> str:
            counts[label] += 1
            return f"[{label}]"
        return pattern.sub(rep, s)

    out = text
    for label, pat in PATTERNS:
        out = sub(label, pat, out)

    # postcode + town right after a street belong to the address
    out = re.sub(r"\[STREET\],?\s*\d{5}\s+[A-ZÄÖÜ][\wäöüß-]+(?:\s*\([^)]*\))?", "[STREET]", out)

    def card(m: re.Match) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn_ok(digits):
            counts["CARD"] += 1
            return "[CARD]"
        return m.group(0)
    out = CARD_RE.sub(card, out)

    # names: those we know (from the application) + names in typical receipt fields
    for name in sorted({n for full in known_names for n in _name_parts(full)}, key=len, reverse=True):
        out, n = re.subn(rf"\b{re.escape(name)}\b", "[NAME]", out, flags=re.I)
        counts["NAME"] += n
    out, n = NAME_CONTEXT.subn(lambda m: m.group(1) + "[NAME]", out)
    counts["NAME"] += n
    out, n = SALUTATION.subn(lambda m: m.group(1) + " [NAME]", out)
    counts["NAME"] += n
    out = re.sub(r"\[NAME\](?:\s+\[NAME\])+", "[NAME]", out)
    return out, {k: v for k, v in counts.items() if v}


def _name_parts(full: str) -> list[str]:
    """'Dr. Max Beispiel' -> ['Dr. Max Beispiel', 'Max', 'Beispiel'] (skip titles and short tokens)."""
    full = re.sub(r"\(.*?\)", "", full).strip()
    titles = {"dr", "prof", "herr", "frau", "mr", "ms", "mrs", "dipl", "ing"}
    parts = [p for p in re.split(r"[\s.,]+", full) if len(p) > 2 and p.lower() not in titles]
    return ([full] if full else []) + parts


def mask_filename(name: str, known_names: Iterable[str] = ()) -> str:
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    masked, _ = mask_text(re.sub(r"[_\-]+", " ", stem), known_names)
    masked = re.sub(r"\s+", "_", masked.replace("[", "").replace("]", "").strip())
    return masked + (("." + ext) if ext else "")


# ---------------------------------------------------------------- pseudonymisation
def _key() -> bytes:
    return config.PSEUDONYM_KEY.encode()


def pseudonym(name: str) -> str:
    """Stable keyed pseudonym (HMAC-SHA256). Without the key it cannot be reversed or recomputed."""
    digest = hmac.new(_key(), name.strip().lower().encode(), hashlib.sha256).hexdigest()[:10]
    return f"P-{digest}"


def _map_file():
    d = config.DATA_DIR / "keys"
    d.mkdir(parents=True, exist_ok=True)
    return d / "pseudonyms.json"


def register(name: str) -> str:
    """Return pseudonym and store the mapping separately from the case data (restricted access)."""
    p = pseudonym(name)
    with _lock:
        f = _map_file()
        m = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        m[p] = name
        f.write_text(json.dumps(m, indent=2, ensure_ascii=False), encoding="utf-8")
        try:
            f.chmod(0o600)
        except OSError:
            pass
    return p


def reidentify(p: str) -> str | None:
    f = _map_file()
    if not f.exists():
        return None
    return json.loads(f.read_text(encoding="utf-8")).get(p)


def forget(p: str) -> None:
    """Erase the mapping (part of Art. 17 erasure)."""
    with _lock:
        f = _map_file()
        if f.exists():
            m = json.loads(f.read_text(encoding="utf-8"))
            m.pop(p, None)
            f.write_text(json.dumps(m, indent=2, ensure_ascii=False), encoding="utf-8")
