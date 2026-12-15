"""HTTP API + web UI.

    uvicorn app.main:app --reload
    http://localhost:8000/login.html   (demo accounts when DEMO_USERS=1: users "traveller",
                                        "traveller2", "hr"; password = DEMO_PASSWORD, or the generated
                                        one in data/keys/demo_password)

Access control: travellers see and change only their own claims; HR sees claims that were
submitted (never drafts) and can return them or mark them as checked; nobody can approve or pay.
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import auth, config, privacy, questions, service, store
from app.auth import User, current_user, require
from app.extraction import llm
from app.logging_setup import setup_logging
from app.models import Case, CaseStatus, TripApplication

setup_logging()
log = logging.getLogger("app")


@asynccontextmanager
async def lifespan(_app):
    auth.ensure_demo_users()
    if not config.SECRETS_FROM_ENV:
        log.warning("secrets generated locally in DATA_DIR/keys - set SESSION_SECRET and PSEUDONYM_KEY for production")
    yield


app = FastAPI(title="AI Travel Refund Assistant", version="0.3.0", lifespan=lifespan,
              description="Research prototype. Drafts claims; HR decides.")
ROOT = Path(__file__).resolve().parent
SAMPLES = config.ROOT / "samples"
MAX_UPLOAD = 15 * 1024 * 1024
ALLOWED = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".txt"}
TRAVELLER_EDITABLE = (CaseStatus.draft, CaseStatus.returned)


@app.middleware("http")
async def request_context(request: Request, call_next):
    """Request id, timing, security headers. Logs never contain request bodies (personal data)."""
    rid = request.headers.get("x-request-id", uuid.uuid4().hex[:12])
    t0 = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        log.exception("unhandled error", extra={"request_id": rid, "path": request.url.path})
        response = JSONResponse({"detail": "internal error", "request_id": rid}, status_code=500)
    response.headers["x-request-id"] = rid
    response.headers["x-content-type-options"] = "nosniff"
    response.headers["x-frame-options"] = "DENY"
    response.headers["referrer-policy"] = "no-referrer"
    response.headers["content-security-policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'"
    if request.url.path.startswith("/api/"):
        log.info("request", extra={"request_id": rid, "method": request.method, "path": request.url.path,
                                   "status": response.status_code, "ms": round(1000 * (time.perf_counter() - t0), 1)})
    return response


# ---------------------------------------------------------------- helpers
def _load(case_id: str) -> Case:
    try:
        return store.load(case_id)
    except KeyError:
        raise HTTPException(404, "case not found")


def _own(case_id: str, user: User, editable: bool = False) -> Case:
    """Traveller access: own case only (admins may act for support)."""
    case = _load(case_id)
    if case.owner != user.username and user.role != "admin":
        raise HTTPException(404, "case not found")        # don't reveal that the id exists
    if editable and case.status not in TRAVELLER_EDITABLE:
        raise HTTPException(409, "claim is with HR and cannot be changed now")
    return case


def _readable(case_id: str, user: User) -> Case:
    case = _load(case_id)
    if user.role in ("hr", "admin") and case.status != CaseStatus.draft:
        return case
    if case.owner == user.username:
        return case
    raise HTTPException(404, "case not found")


def _save(case: Case) -> Case:
    service.refresh(case)
    store.save(case)
    return case


# ---------------------------------------------------------------- auth
class Login(BaseModel):
    username: str
    password: str


@app.post("/api/login")
def login(body: Login, response: Response):
    user = auth.verify(body.username.strip(), body.password)
    if not user:
        log.info("login failed", extra={"user": body.username[:40]})
        raise HTTPException(401, "wrong username or password")
    response.set_cookie(auth.COOKIE, auth.issue_token(user), httponly=True, samesite="strict",
                        secure=config.COOKIE_SECURE, max_age=config.SESSION_HOURS * 3600)
    return {"username": user.username, "role": user.role, "display_name": user.display_name}


@app.post("/api/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


@app.get("/api/me")
def me(user: User = Depends(current_user)):
    return {"username": user.username, "role": user.role, "display_name": user.display_name}


@app.get("/api/health")
def health():
    up = llm.is_available()
    return {"status": "ok", "version": app.version, "extraction_mode": config.EXTRACTION_MODE, "ollama": up,
            "llm_model": config.LLM_MODEL, "models": llm.list_models() if up else [],
            "privacy": {"mask_pii": config.MASK_PII, "pseudonymise": config.PSEUDONYMISE,
                        "retention_days": config.RETENTION_DAYS,
                        "secrets_from_env": config.SECRETS_FROM_ENV, "demo_users": config.DEMO_USERS}}


# ---------------------------------------------------------------- traveller
def _new_case(application: TripApplication, owner: str) -> Case:
    if config.PSEUDONYMISE:
        # the case only holds the pseudonym; the real name lives in a separate, restricted table
        application.traveller = privacy.register(application.traveller)
    return Case(application=application, owner=owner)


@app.post("/api/cases")
def create_case(application: TripApplication, user: User = Depends(require("traveller"))) -> Case:
    if application.planned_end < application.planned_start:
        raise HTTPException(422, "approved end is before approved start")
    case = _new_case(application, user.username)
    case.log("traveller", "case_created")
    return _save(case)


@app.get("/api/cases/{case_id}")
def get_case(case_id: str, user: User = Depends(current_user)) -> Case:
    return _readable(case_id, user)


@app.post("/api/cases/{case_id}/receipts")
async def upload(case_id: str, files: list[UploadFile] = File(...), user: User = Depends(require("traveller"))) -> Case:
    case = _own(case_id, user, editable=True)
    for f in files:
        name = f.filename or "upload"
        if Path(name).suffix.lower() not in ALLOWED:
            raise HTTPException(400, f"file type not allowed: {name}")
        data = await f.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, f"file too large (max 15 MB): {name}")
        try:
            service.add_receipt(case, name, data)
        except ValueError as e:
            raise HTTPException(400, str(e))
    return _save(case)


class FieldEdit(BaseModel):
    field: str
    value: Any


EDITABLE_FIELDS = {"category", "vendor", "amount", "doc_date", "start", "end", "from_location", "to_location",
                   "nights", "distance_km", "currency"}


@app.patch("/api/cases/{case_id}/receipts/{rid}")
def edit_receipt(case_id: str, rid: str, edit: FieldEdit, user: User = Depends(require("traveller"))) -> Case:
    case = _own(case_id, user, editable=True)
    if edit.field not in EDITABLE_FIELDS:
        raise HTTPException(400, "field cannot be edited")
    try:
        questions.set_receipt_field(case, rid, edit.field, edit.value)
    except KeyError:
        raise HTTPException(404, "receipt not found")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return _save(case)


@app.post("/api/cases/{case_id}/receipts/{rid}/verify")
def verify_receipt(case_id: str, rid: str, user: User = Depends(require("traveller"))) -> Case:
    case = _own(case_id, user, editable=True)
    try:
        case.receipt(rid).verified_by_traveller = True
    except KeyError:
        raise HTTPException(404, "receipt not found")
    case.log("traveller", "verified_receipt", receipt=rid)
    return _save(case)


@app.delete("/api/cases/{case_id}/receipts/{rid}")
def remove_receipt(case_id: str, rid: str, user: User = Depends(require("traveller"))) -> Case:
    case = _own(case_id, user, editable=True)
    case.receipts = [r for r in case.receipts if r.id != rid]
    case.log("traveller", "removed_receipt", receipt=rid)
    return _save(case)


class Answer(BaseModel):
    question_id: str
    answer: Any


@app.post("/api/cases/{case_id}/answers")
def answer(case_id: str, a: Answer, user: User = Depends(require("traveller"))) -> Case:
    case = _own(case_id, user, editable=True)
    try:
        questions.apply_answer(case, a.question_id, a.answer)
    except StopIteration:
        raise HTTPException(404, "question not found")
    except (ValueError, TypeError) as e:
        raise HTTPException(400, f"invalid answer: {e}")
    return _save(case)


class TimeEdit(BaseModel):
    departure_time: Optional[str] = None
    return_time: Optional[str] = None


@app.patch("/api/cases/{case_id}/facts")
def edit_facts(case_id: str, t: TimeEdit, user: User = Depends(require("traveller"))) -> Case:
    case = _own(case_id, user, editable=True)
    for k in ("departure_time", "return_time"):
        v = getattr(t, k)
        if v:
            try:
                setattr(case.facts, k, datetime.fromisoformat(v))
            except ValueError:
                raise HTTPException(400, f"invalid date/time: {v}")
            if k not in case.facts.locked:
                case.facts.locked.append(k)
            case.log("traveller", "edited_time", field=k, value=v)
    return _save(case)


class DayEdit(BaseModel):
    private_days: list[str]          # ISO dates the traveller marks as private


@app.patch("/api/cases/{case_id}/days")
def edit_days(case_id: str, d: DayEdit, user: User = Depends(require("traveller"))) -> Case:
    """Editable timeline: the traveller marks trip days as private or business directly."""
    from datetime import date as _date
    case = _own(case_id, user, editable=True)
    try:
        days = sorted({_date.fromisoformat(x) for x in d.private_days})
    except ValueError:
        raise HTTPException(400, "dates must be YYYY-MM-DD")
    case.facts.private_days = days
    case.facts.private_extension = bool(days)
    if "private_extension" not in case.facts.locked:
        case.facts.locked.append("private_extension")
    case.log("traveller", "edited_days", private=[x.isoformat() for x in days])
    return _save(case)


class UiEvent(BaseModel):
    event: str
    detail: dict[str, Any] = {}


@app.post("/api/cases/{case_id}/events")
def ui_event(case_id: str, e: UiEvent, user: User = Depends(require("traveller"))):
    """Interaction logging for the user study (part B). Only event names + small counters."""
    case = _own(case_id, user)
    case.log("traveller", "ui:" + e.event[:40], **{k: v for k, v in list(e.detail.items())[:5]})
    store.save(case)
    return {"ok": True}


@app.post("/api/cases/{case_id}/submit")
def submit(case_id: str, user: User = Depends(require("traveller"))) -> Case:
    case = _own(case_id, user, editable=True)
    service.refresh(case)
    blocking = [i for i in case.claim.issues if i.severity == "blocking"]
    if blocking:
        raise HTTPException(422, {"message": "Please resolve these first", "issues": [i.message for i in blocking]})
    case.status = CaseStatus.submitted
    case.log("traveller", "submitted", total=case.claim.total)
    store.save(case)
    return case


# ---------------------------------------------------------------- listing / HR
@app.get("/api/cases")
def list_cases(user: User = Depends(current_user)) -> list[dict]:
    if user.role in ("hr", "admin"):
        cases = store.all_cases(statuses=("submitted", "returned", "reviewed"))
    else:
        cases = store.all_cases(owner=user.username)
    return [{"id": c.id, "traveller": c.application.traveller, "destination": c.application.destination,
             "start": c.application.planned_start, "status": c.status, "total": c.claim.total,
             "warnings": sum(i.severity != "info" for i in c.claim.issues), "receipts": len(c.receipts)}
            for c in cases]


class Review(BaseModel):
    action: str          # "return" (back to traveller) | "reviewed" (check finished)
    note: str = ""


@app.post("/api/cases/{case_id}/review")
def review(case_id: str, r: Review, user: User = Depends(require("hr"))) -> Case:
    case = _readable(case_id, user)
    if r.action not in ("return", "reviewed"):
        raise HTTPException(400, "action must be 'return' or 'reviewed'")
    if r.action == "return" and not r.note.strip():
        raise HTTPException(422, "a note for the traveller is required when returning a claim")
    case.status = CaseStatus.returned if r.action == "return" else CaseStatus.reviewed
    if r.note:
        case.hr_notes.append(r.note)
    case.log("hr", r.action, by=user.username, note=r.note)
    store.save(case)
    return case


@app.get("/api/cases/{case_id}/handover", response_class=PlainTextResponse)
def handover(case_id: str, user: User = Depends(current_user)) -> str:
    return service.handover_markdown(_readable(case_id, user))


# ---------------------------------------------------------------- knowledge base (RAG)
class KBQuestion(BaseModel):
    question: str


@app.post("/api/kb/ask")
def kb_ask(q: KBQuestion, user: User = Depends(current_user)):
    """Grounded answer with citations; abstains when the guidelines don't cover the question."""
    from app.kb.answer import ask
    if not q.question.strip() or len(q.question) > 500:
        raise HTTPException(400, "question must be 1-500 characters")
    return ask(q.question)


@app.get("/api/kb/section/{section_id:path}")
def kb_section(section_id: str, user: User = Depends(current_user)):
    from app.kb.retrieve import get_index
    for c in get_index().chunks:
        if c["id"] == section_id:
            return {k: c[k] for k in ("id", "doc", "title", "text", "rule_ids")}
    raise HTTPException(404, "section not found")


@app.post("/api/kb/reindex")
def kb_reindex(user: User = Depends(require("hr"))):
    from app.kb.retrieve import get_index
    idx = get_index(rebuild=True)
    return {"chunks": len(idx.chunks), "embed_model": idx.embed_model}


# ---------------------------------------------------------------- data-subject rights (GDPR)
@app.get("/api/cases/{case_id}/export")
def export_case(case_id: str, user: User = Depends(current_user)):
    """Art. 15 / 20: everything stored about this case, machine-readable (JSON)."""
    case = _own(case_id, user)
    data = case.model_dump(mode="json")
    data["_traveller_real_name"] = privacy.reidentify(case.application.traveller)
    data["_note"] = "Original uploaded files are not stored; personal data in receipts was masked before storage."
    return data


@app.delete("/api/cases/{case_id}")
def delete_case(case_id: str, user: User = Depends(current_user)):
    """Art. 17: erase the case. Check legal retention duties (accounting/audit) with HR before production use."""
    case = _own(case_id, user)
    store.delete(case_id)
    if not any(c.application.traveller == case.application.traveller for c in store.all_cases()):
        privacy.forget(case.application.traveller)
    log.info("case deleted", extra={"case": case_id, "by": user.username})
    return {"deleted": case_id}


# ---------------------------------------------------------------- demo
@app.post("/api/demo")
def demo(name: str = "munich_conference", user: User = Depends(require("traveller"))) -> Case:
    d = SAMPLES / name
    if not d.is_dir() or not d.resolve().is_relative_to(SAMPLES.resolve()):
        raise HTTPException(404, "sample not found")
    case = _new_case(TripApplication(**json.loads((d / "application.json").read_text(encoding="utf-8"))), user.username)
    case.log("system", "demo_case_created", sample=name)
    for f in sorted(d.iterdir()):
        if f.name != "application.json":
            service.add_receipt(case, f.name, f.read_bytes())
    return _save(case)


app.mount("/", StaticFiles(directory=ROOT / "web" / "static", html=True), name="static")
