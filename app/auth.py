"""Authentication and role-based access control.

- Passwords: scrypt with per-user salt (no plain text, no fast hashes).
- Sessions: HMAC-signed, expiring token in an HttpOnly, SameSite=Strict cookie.
- Roles: traveller (own claims only), hr (submitted claims of everyone), admin.

For a pilot, replace the login form with single sign-on (SSO) (Shibboleth/SAML or LDAP) and keep
the role checks. Demo accounts are created only when DEMO_USERS=1.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import time
from dataclasses import dataclass
from datetime import datetime

from fastapi import Depends, HTTPException, Request

from app import config, store

COOKIE = "rta_session"


@dataclass
class User:
    username: str
    role: str
    display_name: str


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)


def create_user(username: str, password: str, role: str, display_name: str = "") -> None:
    if len(password) < 8:
        raise ValueError("password must have at least 8 characters")
    salt = os.urandom(16)
    with store.conn() as c:
        c.execute("INSERT OR REPLACE INTO users(username, role, display_name, pw_salt, pw_hash, created_at) "
                  "VALUES (?,?,?,?,?,?)", (username, role, display_name or username, salt, _hash(password, salt),
                                           datetime.now().isoformat(timespec="seconds")))


def verify(username: str, password: str) -> User | None:
    with store.conn() as c:
        row = c.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    if not row:
        _hash(password, b"0" * 16)          # same work either way -> no user-enumeration by timing
        return None
    if hmac.compare_digest(_hash(password, row["pw_salt"]), row["pw_hash"]):
        return User(row["username"], row["role"], row["display_name"])
    return None


def demo_password() -> str:
    """DEMO_PASSWORD if set, otherwise a random one generated per installation (DATA_DIR/keys/demo_password)."""
    return config.DEMO_PASSWORD or config._local_secret("demo_password")[:16]


def ensure_demo_users() -> None:
    """Demo accounts for synthetic-data demos only (DEMO_USERS=1). No password is stored in the code."""
    if not config.DEMO_USERS:
        return
    with store.conn() as c:
        have = {r["username"] for r in c.execute("SELECT username FROM users")}
    pw = demo_password()
    created = False
    for u, role, name in (("traveller", "traveller", "Demo Traveller"),
                          ("traveller2", "traveller", "Second Traveller"),
                          ("hr", "hr", "HR Travel Team")):
        if u not in have:
            create_user(u, pw, role, name)
            created = True
    if created and not config.DEMO_PASSWORD:
        import logging
        logging.getLogger("app").warning("demo accounts created - password in %s", config.DATA_DIR / "keys" / "demo_password")


# ---------------------------------------------------------------- session tokens
def issue_token(user: User) -> str:
    exp = int(time.time()) + config.SESSION_HOURS * 3600
    payload = f"{user.username}|{user.role}|{exp}".encode()
    sig = hmac.new(config.SESSION_SECRET.encode(), payload, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(payload).decode() + "." + base64.urlsafe_b64encode(sig).decode()


def read_token(token: str) -> User | None:
    try:
        p64, s64 = token.split(".")
        payload, sig = base64.urlsafe_b64decode(p64), base64.urlsafe_b64decode(s64)
        good = hmac.new(config.SESSION_SECRET.encode(), payload, hashlib.sha256).digest()
        if not hmac.compare_digest(sig, good):
            return None
        username, role, exp = payload.decode().split("|")
        if int(exp) < time.time():
            return None
        with store.conn() as c:
            row = c.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        return User(row["username"], row["role"], row["display_name"]) if row else None
    except Exception:
        return None


def current_user(request: Request) -> User:
    user = read_token(request.cookies.get(COOKIE, ""))
    if not user:
        raise HTTPException(401, "not logged in")
    return user


def require(*roles: str):
    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles and user.role != "admin":
            raise HTTPException(403, "not allowed for your role")
        return user
    return dep
