"""Runtime settings (environment variables override defaults)."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
# Text model used on OCR output. Vision model is used when the receipt is an image
# and VISION is enabled. Pick models that fit your hardware, e.g.
#   text:   qwen2.5:7b-instruct, llama3.1:8b
#   vision: qwen2.5vl:7b, llama3.2-vision:11b
LLM_MODEL = os.getenv("LLM_MODEL", "qwen2.5:7b-instruct")
VISION_MODEL = os.getenv("VISION_MODEL", "qwen2.5vl:7b")
USE_VISION = os.getenv("USE_VISION", "0") == "1"
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "120"))

# hybrid | ai_only | rules_only | mock  (mock = deterministic fake LLM, for tests/demos only)
EXTRACTION_MODE = os.getenv("EXTRACTION_MODE", "hybrid")

OCR_LANG = os.getenv("OCR_LANG", "deu+eng")
# Pre-processing (upscale + median + autocontrast) is OFF by default: in our grid on degraded
# synthetic scans it lowered amount accuracy (level 2: 7/28 raw vs 1/28 pre-processed). Ablation only.
OCR_PREPROCESS = os.getenv("OCR_PREPROCESS", "0") == "1"
OCR_PSM = os.getenv("OCR_PSM", "6")                  # Tesseract page segmentation mode (6 = uniform block)
RULES_FILE = Path(os.getenv("RULES_FILE", ROOT / "config" / "rules.yaml"))
DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data"))

# ---- data protection (see app/privacy.py, docs/gdpr.md)
MASK_PII = os.getenv("MASK_PII", "1") == "1"          # mask personal data before LLM/storage
PSEUDONYMISE = os.getenv("PSEUDONYMISE", "1") == "1"   # store traveller as keyed pseudonym
# MUST be set to a secret value in any real deployment; keep it outside the data folder.
PSEUDONYM_KEY = os.getenv("PSEUDONYM_KEY") or ""   # filled by _local_secret below if unset
RETENTION_DAYS = int(os.getenv("RETENTION_DAYS", "180"))  # placeholder - set per HR/legal retention rules

# ---- knowledge base (RAG)
EMBED_MODEL = os.getenv("EMBED_MODEL", "bge-m3")       # multilingual embeddings via Ollama
KB_EMBEDDINGS = os.getenv("KB_EMBEDDINGS", "1") == "1"

# ---- authentication
SESSION_SECRET = os.getenv("SESSION_SECRET") or ""
SESSION_HOURS = int(os.getenv("SESSION_HOURS", "8"))
DEMO_USERS = os.getenv("DEMO_USERS", "1") == "1"       # creates demo accounts; set 0 in any real deployment
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "0") == "1"  # set 1 behind HTTPS


# ---- secrets: never stored in the repository
# If not given as environment variables, a random secret is generated once per installation and
# kept in DATA_DIR/keys/ (git-ignored, file mode 600). Set them explicitly in production.
DEMO_PASSWORD = os.getenv("DEMO_PASSWORD") or ""


def _local_secret(name: str) -> str:
    import secrets
    d = DATA_DIR / "keys"
    d.mkdir(parents=True, exist_ok=True)
    f = d / name
    if not f.exists():
        f.write_text(secrets.token_urlsafe(32), encoding="utf-8")
        try:
            f.chmod(0o600)
        except OSError:
            pass
    return f.read_text(encoding="utf-8").strip()


SECRETS_FROM_ENV = bool(PSEUDONYM_KEY and SESSION_SECRET)
PSEUDONYM_KEY = PSEUDONYM_KEY or _local_secret("pseudonym_key")
SESSION_SECRET = SESSION_SECRET or _local_secret("session_secret")
