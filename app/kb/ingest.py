"""Build the knowledge-base index from documents in knowledge/.

Markdown is split along headings (one chunk per section, keeping the heading path);
PDF/TXT are split into overlapping windows per page. `Rule-ID:` lines link a chunk to
calculation rules. Embeddings (Ollama) are cached by content hash, so re-ingesting after
editing one document only re-embeds the changed chunks.

    python -m app.kb.ingest
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from app import config

log = logging.getLogger(__name__)
KB_DIR = config.ROOT / "knowledge"
MAX_CHARS = 1200
OVERLAP = 200


@dataclass
class Chunk:
    id: str
    doc: str
    title: str                 # heading path, e.g. "3. Daily allowance > 3.3 Meals provided"
    text: str
    page: int | None = None
    rule_ids: list[str] = field(default_factory=list)
    hash: str = ""
    embedding: list[float] | None = None


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


def _windows(text: str) -> list[str]:
    text = re.sub(r"[ \t]+", " ", text).strip()
    if len(text) <= MAX_CHARS:
        return [text] if text else []
    out, i = [], 0
    while i < len(text):
        j = min(len(text), i + MAX_CHARS)
        if j < len(text):                       # cut at a sentence end if possible
            k = text.rfind(". ", i + MAX_CHARS // 2, j)
            j = k + 1 if k > 0 else j
        out.append(text[i:j].strip())
        if j >= len(text):
            break
        i = max(j - OVERLAP, i + 1)
    return out


def chunk_markdown(doc: str, md: str) -> list[Chunk]:
    chunks: list[Chunk] = []
    path: list[str] = []
    buf: list[str] = []

    def flush() -> None:
        body = "\n".join(buf).strip()
        buf.clear()
        if not body:
            return
        rule_ids: list[str] = []
        lines = []
        for line in body.splitlines():
            m = re.match(r"\s*Rule-ID:\s*(.+)", line)
            if m:
                rule_ids += [r.strip() for r in m.group(1).split(",") if r.strip()]
            elif not line.startswith(">"):
                lines.append(line)
        text = "\n".join(lines).strip()
        title = " > ".join(path[1:] or path)
        for n, w in enumerate(_windows(text)):
            cid = f"{_slug(Path(doc).stem)}#{_slug(path[-1] if path else 'intro')}" + (f"-{n}" if n else "")
            chunks.append(Chunk(id=cid, doc=doc, title=title, text=w, rule_ids=rule_ids))

    for line in md.splitlines():
        m = re.match(r"^(#{1,4})\s+(.*)", line)
        if m:
            flush()
            level = len(m.group(1))
            path = path[: level - 1] + [m.group(2).strip()]
        else:
            buf.append(line)
    flush()
    return chunks


def chunk_plain(doc: str, pages: list[str]) -> list[Chunk]:
    out = []
    for p, page in enumerate(pages, 1):
        for n, w in enumerate(_windows(page)):
            out.append(Chunk(id=f"{_slug(Path(doc).stem)}#p{p}-{n}", doc=doc, title=f"{doc}, page {p}", text=w, page=p))
    return out


def load_documents(kb_dir: Path = KB_DIR) -> list[Chunk]:
    chunks: list[Chunk] = []
    for f in sorted(kb_dir.iterdir()):
        if f.name.lower() == "readme.md" or f.name.startswith("."):
            continue
        if f.suffix.lower() == ".md":
            chunks += chunk_markdown(f.name, f.read_text(encoding="utf-8"))
        elif f.suffix.lower() == ".txt":
            chunks += chunk_plain(f.name, [f.read_text(encoding="utf-8")])
        elif f.suffix.lower() == ".pdf":
            import pdfplumber
            with pdfplumber.open(f) as pdf:
                chunks += chunk_plain(f.name, [(pg.extract_text() or "") for pg in pdf.pages])
    seen: dict[str, int] = {}
    for c in chunks:                                     # make ids unique
        if c.id in seen:
            seen[c.id] += 1
            c.id = f"{c.id}~{seen[c.id]}"
        else:
            seen[c.id] = 0
        c.hash = hashlib.sha256((c.title + "\n" + c.text).encode()).hexdigest()[:16]
    return chunks


def index_path() -> Path:
    return config.DATA_DIR / "kb_index.json"


def build(embed: bool = True) -> dict:
    from app.kb import embeddings
    chunks = load_documents()
    old = {}
    if index_path().exists():
        old = {c["hash"]: c.get("embedding") for c in json.loads(index_path().read_text(encoding="utf-8"))["chunks"]}
    model = None
    if embed and embeddings.available():
        model = config.EMBED_MODEL
        todo = [c for c in chunks if not old.get(c.hash)]
        vecs = embeddings.embed([f"{c.title}\n{c.text}" for c in todo]) if todo else []
        for c, v in zip(todo, vecs):
            c.embedding = v
        for c in chunks:
            if c.embedding is None:
                c.embedding = old.get(c.hash)
        log.info("embedded %d new chunks with %s", len(todo), model)
    else:
        log.info("embeddings unavailable - keyword retrieval only")
    index = {"embed_model": model, "chunks": [asdict(c) for c in chunks]}
    index_path().parent.mkdir(parents=True, exist_ok=True)
    index_path().write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
    return index


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    idx = build()
    print(f"{len(idx['chunks'])} chunks indexed from {KB_DIR} (embeddings: {idx['embed_model'] or 'off'})")
