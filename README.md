# AI Travel Refund Assistant

**An AI assistant that turns a pile of travel receipts into a complete, checked and fully explained expense claim, running entirely on local hardware.**

> Research prototype · synthetic data only · Python, FastAPI, local LLM (Ollama), Tesseract OCR, RAG

### The problem
After a business trip, travellers fill in expense forms by hand, and HR checks every receipt against the travel rules. Claims arrive incomplete: missing departure times, unclear meals, private days mixed into the trip. Each gap costs HR another round of e-mails. Cloud AI is not an option, because receipts contain personal data.

### What the system does, end to end

| Step | What happens | How |
|---|---|---|
| **1. Upload** | The traveller enters the approved trip and uploads photos, scans or PDFs of the receipts. | Web app with traveller and HR logins |
| **2. Read** | Text is read from every document. | Tesseract OCR; PDF text layer |
| **3. Protect** | Names, addresses, e-mail, phone, card and bank numbers, IDs and birth dates are masked **before** anything else sees the text. Originals are not stored, and travellers are stored under pseudonyms. | Privacy by design (GDPR) |
| **4. Extract** | A **local LLM** and pattern rules each extract amount, dates, times, route, hotel nights and meals. Their answers are cross-checked against each other and against the document text, so every field gets a confidence and an evidence snippet. | Hybrid AI with verification |
| **5. Reconstruct and ask** | The system rebuilds the journey as an editable timeline and asks **only what is missing**, such as travel times, free meals or private days, each with "why we ask". | Targeted questions |
| **6. Calculate** | A deterministic rules engine computes daily allowances, meal deductions, hotel caps and mileage. Every line shows the rule, the calculation, the source receipts and a **§ citation** of the guideline. | Versioned `rules.yaml`, no AI in the maths |
| **7. Review** | HR receives a draft with the points to check, all evidence and a full audit log, and returns it or marks it as checked. The system **cannot approve claims or pay out refunds**: people stay in control. | Human in the loop |

Throughout, a **rules assistant (RAG)** answers questions like *"Is hotel breakfast deducted?"*. It answers only from the guideline documents, always cites the section, and says *"not covered – ask HR"* instead of guessing.

### What the research shows so far (synthetic data)
- **OCR is the bottleneck:** 98.7 % of fields are read correctly from clean scans, but only 26 % from blurry ones.
- **Completeness ≠ correctness:** on bad scans, the questions make 93 % of claims complete, yet only 10 % have the right total, because misread values look certain. Catching these silent errors is the job of the hybrid verification.
- **The RAG works within one language:** English questions over the English guideline reach 100 % Hit@1, German ones 73 %. Multilingual embeddings are the next hypothesis.

All of it is measured with confidence intervals, significance tests and calibration checks, and is reproducible with one command ([`eval/results/REPORT.md`](eval/results/REPORT.md)).

<p align="center"><img src="docs/images/screens/06_claim_draft_citations.png" width="860" alt="Claim draft: each line shows rule, calculation, source receipts and guideline citation"></p>

**Contents:** [Screens](#screens) · [Architecture](#architecture) · [How it works](#how-it-works) · [Data protection](#data-protection-gdpr) · [Research](#research-and-evaluation) · [Quick start](#quick-start) · [Repository map](#repository-map) · [Status](#status-and-limits)

## What makes it more than a demo

| | |
|---|---|
| **Hybrid AI with verification** | LLM output is cross-checked against rule extraction and grounded in the source text. Every field has a confidence, an evidence snippet and a provenance record. |
| **Explainable calculation** | `config/rules.yaml` (versioned, valid-from dates) → every claim line has a rule id, a plain-language explanation, source receipts and a guideline citation. |
| **RAG with guarantees in code** | Invented citations are removed, uncited answers are not shown, and the assistant abstains on out-of-scope questions. Covered by tests. |
| **Privacy by design (GDPR)** | Local AI only; masking before processing; pseudonymised travellers; export, deletion and retention; no secrets in the repository. |
| **Security** | scrypt passwords, signed session cookies, role-based access (travellers see only their own claims, HR never sees drafts), upload limits, security headers, logs without personal data. |
| **Research-grade evaluation** | Ablations, 95 % bootstrap CIs, McNemar tests, calibration (ECE, AUROC), robustness curves, end-to-end simulation, RAG benchmark with dev/test split, verified references. |
| **Engineering** | 36 tests, ruff, GitHub Actions CI, Docker (non-root, health check), Makefile, `.env.example`. |

## Screens

| | |
|---|---|
| ![login](docs/images/screens/01_login.png) **Sign-in with roles** (traveller / HR) | ![receipt](docs/images/screens/02_receipt_check_masked.png) **Check what was read.** Every field shows its evidence; personal data is masked 🔒 |
| ![questions](docs/images/screens/03_targeted_questions.png) **Only what is missing.** Each question says why it is asked | ![timeline](docs/images/screens/04_journey_timeline.png) **Editable journey.** Times, private days, links to receipts |
| ![rag](docs/images/screens/05_rules_assistant.png) **Rules assistant (RAG).** Answers only from the guidelines, with citations | ![citation](docs/images/screens/07_guideline_citation.png) **§ citation** on every claim line opens the guideline text |
| ![hr](docs/images/screens/08_hr_review.png) **HR review.** Points to check, pseudonymised traveller | ![calc](docs/images/screens/09_hr_calculation.png) **Traceable calculation.** Rule id, explanation, sources |

## Architecture

<p align="center"><img src="docs/images/architecture.png" width="560" alt="System architecture"></p>

Everything runs locally: OCR, the LLM and the embeddings. Design decisions (ADRs) are in [`docs/architecture.md`](docs/architecture.md). The data model is in [`docs/images/data_model.png`](docs/images/data_model.png).

## How it works

**Claim lifecycle.** The traveller prepares the claim and HR checks it. There is no approve or pay function.

<p align="center"><img src="docs/images/claim_lifecycle.png" width="760" alt="Claim lifecycle sequence diagram"></p>

**Hybrid extraction.** The LLM output is cross-checked against the rule extractor and grounded in the document text. The result is a per-field confidence that drives the flags and questions.

<p align="center"><img src="docs/images/hybrid_extraction.png" width="820" alt="Hybrid extraction decision logic"></p>

**RAG with guarantees enforced in code.** Invented citations are removed, uncited answers are never shown as answers, and the assistant abstains when the guidelines don't cover a question.

<p align="center"><img src="docs/images/rag.png" width="480" alt="RAG pipeline with abstention and citation checks"></p>

**Process: as-is vs to-be** (the as-is model is a hypothesis to validate with HR, see [`docs/process_model.md`](docs/process_model.md)).

| As-is (hypothesis) | To-be |
|---|---|
| <img src="docs/images/process_asis.png" width="380"> | <img src="docs/images/process_tobe.png" width="260"> |

## Data protection (GDPR)

<p align="center"><img src="docs/images/data_protection.png" width="820" alt="Data protection flow"></p>

- Local AI only.
- Names, addresses, e-mail, phone numbers, cards (Luhn-checked), IBANs, IDs and birth dates are masked **before** the LLM, storage or HR see the text.
- Original uploads are never stored.
- Travellers are stored under keyed pseudonyms.
- Travellers can export or delete their data, and a retention purge removes old cases.
- No secrets are in the repository: if not set, keys and the demo password are generated per installation in `data/keys/`, which Git ignores.

Details and open points are in [`docs/gdpr.md`](docs/gdpr.md).

## Research and evaluation

<p align="center"><img src="docs/images/evaluation.png" width="820" alt="Evaluation design"></p>

Research questions, hypotheses, protocol, threats to validity and verified references are in [`docs/research/research_design.md`](docs/research/research_design.md).

| Robustness (synthetic data, rules-only) | Reliability |
|---|---|
| <img src="docs/images/fig_robustness.png" width="420"> | <img src="docs/images/fig_reliability.png" width="300"> |

**Preliminary findings (synthetic data, development only):**
- **OCR is the bottleneck** on degraded scans: field accuracy is 98.7 % on clean scans and 26 % on degraded ones.
- **Classic OCR pre-processing doesn't help.** It is a negative result.
- **Completeness without correctness:** the dialogue completes 93 % of claims from bad scans, but only 10 % have the correct total. This is the case for the hybrid grounding.
- **Keyword RAG works within a language, not across languages:** EN Hit@1 is 100 %, DE is 73 %. Multilingual embeddings are the next hypothesis.

Full results are in [`eval/results/REPORT.md`](eval/results/REPORT.md).

## Quick start

```bash
sudo apt install tesseract-ocr tesseract-ocr-deu    # macOS: brew install tesseract tesseract-lang
pip install -e ".[dev]"
DEMO_PASSWORD=choose-a-demo-password make demo       # deterministic fake LLM, runs anywhere
# open http://localhost:8000/login.html
#   traveller / <DEMO_PASSWORD>  → "Load demo trip"
#   hr        / <DEMO_PASSWORD>  → review the submitted claim
make test                                            # 36 tests
```

**With the real local LLM:** install [Ollama](https://ollama.com), then run

```bash
ollama pull qwen2.5:7b-instruct
ollama pull bge-m3
make ingest
make run
```

Alternatively, copy `.env.example` to `.env` and run `docker compose up`.

```bash
make experiments                  # E1–E5 → eval/results/REPORT.md + figures
make kb-eval                      # RAG retrieval / abstention benchmark
make ocr-ablation                 # OCR configuration ablation
python tools/render_diagrams.py   # re-render docs/diagrams/*.mmd → docs/images/
```

## Repository map

| Path | Content |
|---|---|
| `app/extraction/` | OCR, rule extractor, Ollama client, hybrid reconciliation |
| `app/kb/` + `knowledge/` | RAG: ingestion, hybrid retrieval, grounded answers, citations |
| `app/rules/` + `config/rules.yaml` | deterministic calculation |
| `app/timeline.py`, `app/questions.py` | trip reconstruction, targeted dialogue |
| `app/web/static/` | traveller, HR and login screens; interaction logging |
| `app/privacy.py`, `app/retention.py`, `app/auth.py` | GDPR measures, access control |
| `eval/` | synthetic data, degradation, experiments, statistics, benchmarks |
| `docs/research/research_design.md` | RQs, hypotheses, protocol, threats to validity, references |
| `docs/process_model.md`, `docs/pilot_roadmap.md` | as-is/to-be process, roadmap to a pilot |
| `docs/diagrams/` → `docs/images/` | Mermaid sources, rendered diagrams, screenshots |
| `docs/` | architecture + ADRs, GDPR, user study, HR questions, demo script |

## Status and limits

- **Placeholders:** rule amounts and the guideline text are placeholders until HR confirms them (`docs/hr_questions.md`). Replace `knowledge/*PLACEHOLDER*` with the official guideline documents.
- **Synthetic data only:** all data is synthetic. Real results require approved, anonymised real receipts.
- **LLM runs pending:** the LLM-based modes need a machine with Ollama. The numbers above come from the rules-only mode.
- **Before a pilot:** single sign-on (SSO), PostgreSQL, HTTPS and a review by the data protection officer (`docs/pilot_roadmap.md`).
