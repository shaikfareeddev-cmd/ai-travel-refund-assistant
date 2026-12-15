"""Storage limitation (GDPR Art. 5(1)(e)): delete cases older than RETENTION_DAYS.

A case's age is measured from its last activity. Only finished cases (reviewed) and
abandoned drafts are purged. Run daily, e.g. cron:  python -m app.retention
RETENTION_DAYS is a placeholder - the real period follows HR / legal retention rules.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta

from app import config, privacy, store
from app.models import CaseStatus


def purge(days: int | None = None, dry_run: bool = False) -> list[str]:
    days = config.RETENTION_DAYS if days is None else days
    cutoff = datetime.now() - timedelta(days=days)
    removed = []
    for c in store.all_cases():
        last = max((a.at for a in c.audit), default=datetime.min)
        if last < cutoff and c.status in (CaseStatus.reviewed, CaseStatus.draft):
            removed.append(c.id)
            if not dry_run:
                store.delete(c.id)
    if not dry_run:
        used = {c.application.traveller for c in store.all_cases()}
        f = privacy._map_file()
        if f.exists():
            import json
            for p in list(json.loads(f.read_text(encoding="utf-8"))):
                if p not in used:
                    privacy.forget(p)
    return removed


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    print("removed:" if not a.dry_run else "would remove:", purge(a.days, a.dry_run))
