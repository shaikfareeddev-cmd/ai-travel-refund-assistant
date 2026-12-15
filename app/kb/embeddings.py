"""Local embeddings via Ollama (default: bge-m3, multilingual - handles German and English)."""
from __future__ import annotations

import math

import httpx

from app import config


def available() -> bool:
    try:
        r = httpx.get(f"{config.OLLAMA_URL}/api/tags", timeout=2)
        names = [m["name"] for m in r.json().get("models", [])]
        return any(n.split(":")[0] == config.EMBED_MODEL.split(":")[0] for n in names)
    except Exception:
        return False


def embed(texts: list[str]) -> list[list[float]]:
    r = httpx.post(f"{config.OLLAMA_URL}/api/embed", json={"model": config.EMBED_MODEL, "input": texts},
                   timeout=config.LLM_TIMEOUT)
    r.raise_for_status()
    return r.json()["embeddings"]


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0
