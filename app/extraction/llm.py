"""Local LLM extraction via Ollama (https://ollama.com).

Runs entirely on your own machine/server. Uses Ollama's structured-output
feature (JSON schema in `format`) plus temperature 0 and a fixed seed so the
same document gives the same answer as far as the model allows.
"""
from __future__ import annotations

import base64
import json
from typing import Any, Optional

import httpx

from app import config

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "category": {"type": "string", "enum": ["transport", "accommodation", "meal", "registration", "local_transport", "other"]},
        "vendor": {"type": ["string", "null"]},
        "doc_date": {"type": ["string", "null"], "description": "YYYY-MM-DD"},
        "start": {"type": ["string", "null"], "description": "departure or check-in, YYYY-MM-DDTHH:MM"},
        "end": {"type": ["string", "null"], "description": "arrival or check-out, YYYY-MM-DDTHH:MM"},
        "from_location": {"type": ["string", "null"]},
        "to_location": {"type": ["string", "null"]},
        "nights": {"type": ["integer", "null"]},
        "distance_km": {"type": ["number", "null"]},
        "amount": {"type": ["number", "null"], "description": "final total paid"},
        "currency": {"type": "string"},
        "breakfast_included": {"type": ["boolean", "null"]},
        "lunch_included": {"type": ["boolean", "null"]},
        "dinner_included": {"type": ["boolean", "null"]},
    },
    "required": ["category", "amount", "currency"],
}

PROMPT = """You extract data from a business-travel receipt for a German organisation.
Return ONLY JSON matching the schema. Rules:
- Use null when a value is not stated. Never guess.
- amount = the final total actually paid (Gesamt/Summe/Total), as a number.
- Dates as YYYY-MM-DD, datetimes as YYYY-MM-DDTHH:MM.
- For train/flight tickets: start = departure, end = arrival.
- For hotels: start = check-in date, end = check-out date, nights = number of nights.
- breakfast_included = true only if the receipt says breakfast is included or billed.

Receipt text:
\"\"\"
{text}
\"\"\"
"""


class LLMUnavailable(RuntimeError):
    pass


def is_available() -> bool:
    try:
        r = httpx.get(f"{config.OLLAMA_URL}/api/tags", timeout=2)
        return r.status_code == 200
    except httpx.HTTPError:
        return False


def list_models() -> list[str]:
    try:
        r = httpx.get(f"{config.OLLAMA_URL}/api/tags", timeout=2)
        return [m["name"] for m in r.json().get("models", [])]
    except Exception:
        return []


def extract(text: str, image: Optional[bytes] = None, model: Optional[str] = None) -> dict[str, Any]:
    use_vision = image is not None and config.USE_VISION
    payload: dict[str, Any] = {
        "model": model or (config.VISION_MODEL if use_vision else config.LLM_MODEL),
        "messages": [{"role": "user", "content": PROMPT.format(text=text[:6000])}],
        "format": SCHEMA,
        "stream": False,
        "options": {"temperature": 0, "seed": 42},
    }
    if use_vision:
        payload["messages"][0]["images"] = [base64.b64encode(image).decode()]
    try:
        r = httpx.post(f"{config.OLLAMA_URL}/api/chat", json=payload, timeout=config.LLM_TIMEOUT)
        r.raise_for_status()
    except httpx.HTTPError as e:
        raise LLMUnavailable(str(e)) from e
    content = r.json()["message"]["content"]
    try:
        return json.loads(content)
    except json.JSONDecodeError as e:
        raise LLMUnavailable(f"Model returned invalid JSON: {content[:200]}") from e


def mock_extract(text: str, image: Optional[bytes] = None, model: Optional[str] = None) -> dict[str, Any]:
    """Deterministic stand-in for the LLM, built on the rule extractor.

    ONLY for tests, UI demos and environments without Ollama. Never report
    results produced with this as LLM results in an evaluation.
    """
    from app.extraction import rule_based
    r = rule_based.extract(text)
    out: dict[str, Any] = {"currency": "EUR", "category": "other", "amount": None}
    for k, v in r.items():
        val = v["value"]
        if hasattr(val, "isoformat"):
            val = val.isoformat()[:16] if k in ("start", "end") else val.isoformat()
        if k.startswith("meals."):
            out[k.split(".")[1] + "_included"] = val
        else:
            out[k] = val
    return out
