# Privacy & security notes

Built in from the start, not later.

See `docs/gdpr.md` for the full GDPR mapping.

**Already in the prototype**
- Personal data masking right after OCR, pseudonymised travellers, export/delete, retention purge.
- All AI runs locally (Ollama); no receipt or personal data goes to external services.
- Full audit log of extraction, edits, answers, submission and HR actions.
- System never approves or pays; HR decides.
- Synthetic data only in repo and tests.

**Needed before any pilot with real data**
- Authentication (SSO / Shibboleth or LDAP) and roles: traveller sees own cases, HR sees assigned cases.
- Database with encryption at rest instead of JSON files; backups; retention/deletion periods per HR rules.
- HTTPS, CSRF protection, upload size/type limits, malware scan of uploads.
- Record of processing activities (Art. 30 GDPR) and DPIA check with the data protection officer; staff council (Personalrat) involvement if behaviour/performance could be inferred.
- Model hosting on self-hosted hardware; pin model versions for reproducibility.
