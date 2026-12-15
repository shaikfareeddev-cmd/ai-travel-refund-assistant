# Roadmap: from prototype to pilot

*Draft roadmap, to be refined with HR and IT.*

## Phase 0 – Foundations
- Confirm the HR rules (`docs/hr_questions.md`) → `config/rules.yaml` v1, with HR sign-off on every rule id.
- Replace the placeholder guideline with the official guideline documents → `make ingest`.
- Get the anonymised test set approved by HR and the data protection officer. Annotate it with two annotators.
- Validate the as-is process model and agree the priority cases (`docs/process_model.md`).
- Fix the research questions (`docs/research/research_design.md`).

## Phase 1 – Real-data iteration
- Run the LLM modes on real receipts and compare hybrid with LLM-only (E1–E5). Choose the model and hardware.
- Measure masking recall on real receipts and add an NER model if needed.
- Run the HR review sessions on successive prototypes (co-design).

## Phase 2 – Evaluation
- Run the user study with travellers and HR (`docs/user_study.md`).
- Run the final frozen-test-set evaluation and document the limitations.

## Phase 3 – Pilot preparation (needs management decisions)

| Topic | Needed for a pilot |
|---|---|
| Identity | Single sign-on (Shibboleth/SAML or LDAP) instead of local accounts; roles from the directory |
| Data | PostgreSQL with encryption at rest, backups, retention periods from HR/legal |
| Hosting | Own data centre; a GPU or Apple-silicon server for the LLM; pinned model versions |
| Security | HTTPS, penetration test, dependency scanning, logging and monitoring |
| Compliance | Record of processing, DPIA check, staff council agreement, AI Act assessment, accessibility (BITV 2.0) |
| Integration | Export to the existing HR/finance system (approval and payment stay there); import of application data |
| Operations | Owner in HR, IT contact, process for rule updates (new per-diem rates each year), user guide |
| Scope | Start with one faculty or department and domestic trips; foreign trips and currencies later |

## Risks

| Risk | Mitigation |
|---|---|
| Silent extraction errors (complete but wrong) | Hybrid grounding, confidence flags, HR spot checks, measured in E3/E4 |
| Rule changes (new per-diem rates) | Versioned `rules.yaml` with valid-from dates; tests per rule |
| Over-trust by HR (automation bias) | No auto-approval; evidence view; flags; training |
| Real receipts very different from synthetic ones | Early real-data test in Phase 1; vision-model fallback |
| Privacy incident | Masking before processing, pseudonymisation, minimal logs, access control |
