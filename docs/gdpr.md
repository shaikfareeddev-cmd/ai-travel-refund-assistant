# Data protection (GDPR): what the prototype does

> This is a technical design note, not legal advice. Before any use with real data, the organisation's data
> protection officer must review it, including the record of processing, a DPIA check, the legal
> basis, retention periods and the staff council (Personalrat). Pseudonymised data is still
> personal data (Recital 26 GDPR).

## Personal data masking (data minimisation)

The calculation needs amounts, dates, times, routes, hotel nights and which meals were included.
It does **not** need who the guest was, where they live or how they paid. So right after OCR,
`app/privacy.py` replaces the following with placeholders, **before** the local LLM, the rule
extractor, storage, the UI or the HR handover see the text:

| Data | Placeholder | How it is detected |
|---|---|---|
| Traveller's name (from the application) | `[NAME]` | exact match of full name and its parts |
| Other names | `[NAME]` | after "Gast/Guest/Name/Reisender/Passenger/Herr/Frau/Mr/Ms" |
| E-mail | `[EMAIL]` | pattern |
| Phone/fax | `[PHONE]` | after "Tel/Telefon/Mobil/Fax" or starting with + |
| Street address (incl. postcode + town after it) | `[STREET]` | street-type word + house number |
| Payment card | `[CARD]` | 13–19 digits **and** valid Luhn checksum (so invoice numbers are kept) |
| IBAN | `[IBAN]` | pattern |
| Customer / rail card / ID / passport / staff / tax ID / frequent-flyer numbers | `[ID]` | after the label |
| Date of birth | `[DOB]` | after "geb./Geburtsdatum/date of birth" |

Also:
- **File names** are masked (`Beispiel_hotel.pdf` → `NAME_hotel.pdf`).
- **Original uploads are not stored.** Only the masked text and the extracted fields are kept.
- **Vision model is not used while masking is on**, because an image can't be masked. Text goes through OCR, then masking, then the LLM.
- Each receipt stores only **counts** of what was masked (`pii_masked`), shown as a 🔒 badge.

**Measured effect** on 20 synthetic trips with names, e-mails and card numbers on the hotel bills:
- Extraction accuracy is unchanged with masking on or off (the remaining errors are OCR misreads).
- The traveller's name stayed in stored text **0 times with masking and 13 times without**.
- Run it yourself: `python -m eval.run_eval --files png` (`name_leaks` column).

**Known limits:** masking uses patterns, so it will miss things (unusual formats, names without a
label, handwriting). Future work could measure recall on real receipts or test an NER model such as
spaCy `de_core_news_lg` or GLiNER locally.

## Pseudonymisation

- When a case is created, the traveller's name is replaced by a keyed pseudonym: `P-` followed by part of an HMAC-SHA256 of the name.
- The name ↔ pseudonym table lives in a separate file (`data/keys/pseudonyms.json`, access 600). HR lists and case files only show the pseudonym.
- `PSEUDONYM_KEY` should be set to a secret kept outside the data folder. If it is unset, a random key is generated per installation in `data/keys/`, which is git-ignored and never in the repository.

## Rights and principles

| GDPR | In the prototype |
|---|---|
| Art. 5(1)(c) minimisation, Art. 25 privacy by design and by default | Masking before any processing; local AI only; masking and pseudonymisation **on by default** |
| Art. 5(1)(e) storage limitation | `python -m app.retention` deletes reviewed or abandoned cases after `RETENTION_DAYS` (placeholder 180, to be replaced by the real retention period) |
| Art. 5(1)(f), Art. 32 security | Pseudonyms, separate key table, audit log. **Missing:** login, roles, encryption at rest, HTTPS |
| Art. 13 information | "How your data is protected" text on the start screen; a full privacy notice must come from the organisation |
| Art. 15 access, Art. 20 portability | "Download my data" button → `GET /api/cases/{id}/export` (JSON) |
| Art. 16 rectification | Traveller can correct any field; every change is logged |
| Art. 17 erasure | "Delete claim" button → `DELETE /api/cases/{id}`, which also removes the pseudonym mapping. In practice, legal retention duties for accounting records may limit this (Art. 17(3)(b)), so confirm with HR first |
| Art. 22 automated decisions | The system makes no decisions: it drafts, and HR decides. There is no approve or pay function |
| Art. 30 / 35 | Record of processing and DPIA check: to do with the data protection officer |

**Also to check:** the national legal basis for processing staff data for a public
employer (state data protection law / employee data rules), and whether the EU AI Act applies
to this use case. The system supports an administrative process and does not evaluate staff, but
that assessment belongs to the organisation.

## Settings

```
MASK_PII=1            # default on
PSEUDONYMISE=1        # default on
PSEUDONYM_KEY=...     # set in production; otherwise generated per installation
RETENTION_DAYS=180    # placeholder
```
