# Architecture

Rendered versions: `docs/images/architecture.png`, `claim_lifecycle.png`, `hybrid_extraction.png`, `rag.png`, `data_model.png`. Sources are in `docs/diagrams/`.

## Components

```mermaid
flowchart LR
  subgraph Browser
    T[Traveller UI] --- H[HR review UI]
  end
  subgraph Server["FastAPI app (self-hosted machine)"]
    A[Auth + roles] --> API[API]
    API --> P[Extraction pipeline]
    P --> O[OCR - Tesseract]
    P --> M[PII masking]
    P --> L[Local LLM - Ollama]
    P --> R[Rule extractor]
    API --> TL[Timeline + trip facts]
    API --> Q[Question generator]
    API --> E[Rules engine - rules.yaml]
    API --> KB[RAG: BM25 + embeddings]
    KB --> L
    E --> KB
    API --> DB[(SQLite)]
    M --> PS[(Pseudonym table - separate)]
  end
  T -->|HTTPS, session cookie| A
  H -->|HTTPS, session cookie| A
```

Nothing leaves the server. The LLM, the embeddings and OCR all run locally.

## Claim lifecycle

```mermaid
sequenceDiagram
  participant Tr as Traveller
  participant S as System
  participant HR
  Tr->>S: application data + receipts
  S->>S: OCR → mask personal data → LLM + rules → reconcile (confidence, evidence)
  S->>S: timeline, trip facts, rules engine → draft + issues + citations
  S-->>Tr: fields to check, targeted questions ("why we ask")
  Tr->>S: corrections, answers, confirms receipts
  S->>S: recalculate (deterministic)
  Tr->>S: submit (only without blocking issues)
  HR->>S: review evidence, citations, audit log
  HR-->>Tr: return with note  OR  mark as checked
  Note over S,HR: no approval / payment function exists
```

## Hybrid extraction: field reconciliation

For each field, the LLM value and the rule value are compared:

| Situation | Value used | Confidence |
|---|---|---|
| Both agree | agreed value | 0.95 |
| They disagree, only the LLM value appears in the document text | LLM | 0.70 (flagged note) |
| They disagree otherwise | rules (reproducible, has a source snippet) | 0.50 → flagged, a question is asked |
| Only the LLM found it, and it appears in the text | LLM | 0.80 |
| Only the LLM found it, and it can't be checked | LLM | 0.65 |
| Only the LLM found it, and it is **not** in the text | LLM | 0.35 → flagged |
| Only the rules found it | rules | 0.75 |

After reconciliation, plausibility checks run: amount range, end ≥ start, and nights matching the check-in/check-out dates.

## Architecture decisions (short ADRs)

| # | Decision | Why | Consequence |
|---|---|---|---|
| 1 | **Local LLM via Ollama**, no cloud API | GDPR and data sovereignty; HR data stays in-house | Needs a GPU or Apple Silicon for good speed; model quality below the largest cloud models |
| 2 | **AI only interprets documents; calculation is deterministic** (`rules.yaml`) | Reproducible, auditable, HR can change the rules without code | Rules must be maintained; every line has a rule id and citation |
| 3 | **Hybrid with grounding** instead of trusting the LLM | Catches hallucinated values; makes confidence meaningful | Rule extractor needs patterns; evaluated against an LLM-only baseline |
| 4 | **Mask personal data before the LLM** | Data minimisation (Art. 5(1)(c), Art. 25) | Vision mode disabled while masking is on; masking recall must be measured |
| 5 | **Human in the loop; no approve/pay function** | Art. 22 GDPR; accountability stays with HR | HR still does the final check, the system makes it faster and more complete |
| 6 | **RAG with enforced citations and abstention** | Answers must be traceable to official text | Some answerable questions are declined (measured as false abstention) |
| 7 | **SQLite + JSON documents** | Zero-ops prototype; schema evolves with the research | Swap for PostgreSQL in a pilot (only `app/store.py` changes) |
| 8 | **Session cookie + scrypt; SSO later** | Real role separation now; simple to replace | Replace the login with Shibboleth/LDAP for a pilot |
