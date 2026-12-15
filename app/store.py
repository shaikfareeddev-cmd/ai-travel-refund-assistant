"""Persistence: SQLite (stdlib, no server needed).

Cases are stored as validated JSON documents plus indexed columns for listing and access
control. Swap for PostgreSQL in a pilot by re-implementing these few functions.
"""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime

from app import config
from app.models import Case

_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (
    id TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    traveller TEXT NOT NULL,
    status TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cases_owner ON cases(owner);
CREATE INDEX IF NOT EXISTS idx_cases_status ON cases(status);
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    role TEXT NOT NULL CHECK (role IN ('traveller', 'hr', 'admin')),
    display_name TEXT NOT NULL,
    pw_salt BLOB NOT NULL,
    pw_hash BLOB NOT NULL,
    created_at TEXT NOT NULL
);
"""


def db_path():
    return config.DATA_DIR / "refund.db"


@contextmanager
def conn():
    with _lock:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(db_path())
        c.row_factory = sqlite3.Row
        try:
            c.executescript(SCHEMA)
            yield c
            c.commit()
        finally:
            c.close()


def save(case: Case) -> None:
    with conn() as c:
        c.execute("INSERT INTO cases(id, owner, traveller, status, updated_at, data) VALUES (?,?,?,?,?,?) "
                  "ON CONFLICT(id) DO UPDATE SET owner=excluded.owner, traveller=excluded.traveller, "
                  "status=excluded.status, updated_at=excluded.updated_at, data=excluded.data",
                  (case.id, case.owner, case.application.traveller, case.status.value,
                   datetime.now().isoformat(timespec="seconds"), case.model_dump_json()))


def load(case_id: str) -> Case:
    with conn() as c:
        row = c.execute("SELECT data FROM cases WHERE id=?", (case_id,)).fetchone()
    if not row:
        raise KeyError(case_id)
    return Case.model_validate_json(row["data"])


def all_cases(owner: str | None = None, statuses: tuple[str, ...] | None = None) -> list[Case]:
    q, args = "SELECT data FROM cases WHERE 1=1", []
    if owner is not None:
        q += " AND owner=?"
        args.append(owner)
    if statuses:
        q += f" AND status IN ({','.join('?' * len(statuses))})"
        args += list(statuses)
    with conn() as c:
        rows = c.execute(q + " ORDER BY updated_at DESC", args).fetchall()
    return [Case.model_validate_json(r["data"]) for r in rows]


def delete(case_id: str) -> None:
    with conn() as c:
        c.execute("DELETE FROM cases WHERE id=?", (case_id,))
