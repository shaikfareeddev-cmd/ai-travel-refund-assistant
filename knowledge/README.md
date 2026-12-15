# Knowledge base sources

The assistant answers travellers' questions **only** from the documents in this folder and cites them.

**Replace the placeholder files with the official guideline documents** (travel guideline,
HR circulars, forms instructions, FAQ) as PDF, Markdown or text, then rebuild the index:

    python -m app.kb.ingest

Markdown tips (optional): use `##`/`###` headings for sections and add a line
`Rule-ID: per_diem.full_day, ...` to link a section to the calculation rules, so every claim
line can cite the guideline text it is based on.
