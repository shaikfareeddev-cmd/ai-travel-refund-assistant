"""Unit + workflow tests. Run: pytest -q   (no Ollama needed; uses mock/rules modes)"""
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from app import config, privacy, questions, service
from app.extraction import pipeline, rule_based
from app.models import Case, Category, MealsIncluded, Receipt, TripApplication
from app.rules import engine

APP = TripApplication(traveller="T", destination="München", purpose="Conf",
                      planned_start=date(2027, 3, 10), planned_end=date(2027, 3, 12))


def ticket(start, end, amount=50.0):
    return Receipt(filename="t.txt", category=Category.transport, start=start, end=end, amount=amount)


# ---------- extraction ----------
def test_parse_amount_formats():
    assert rule_based.parse_amount("1.234,56") == 1234.56
    assert rule_based.parse_amount("89,90") == 89.90
    assert rule_based.parse_amount("1,234.56") == 1234.56


def test_rules_extract_train_ticket():
    txt = "RailCo\nAusgestellt am 20.02.2027\nHinfahrt am 10.03.2027\nab 07:04 Kassel Hbf\nan 11:02 München Hbf\nGesamtpreis 89,90 €"
    r = rule_based.extract(txt)
    assert r["category"]["value"] == "transport"
    assert r["amount"]["value"] == 89.90
    assert r["start"]["value"] == datetime(2027, 3, 10, 7, 4)   # travel date, not issue date
    assert "München" in r["to_location"]["value"]


def test_overnight_connection_rolls_date():
    txt = "RailCo\nDatum: 13.10.2027\nAbfahrt 19:46 Bremen Hbf\nAnkunft 01:20 Kassel Hbf\nSumme: 40,00 EUR"
    r = rule_based.extract(txt)
    assert r["end"]["value"] == datetime(2027, 10, 14, 1, 20)


def test_hybrid_flags_ungrounded_llm_value():
    txt = "Hotel X\nRechnungsdatum: 12.03.2027\nGesamtbetrag 200,00 €"
    fake = lambda text, image=None: {"category": "accommodation", "amount": 250.0, "currency": "EUR"}
    r = pipeline.process("h.txt", b"", mode="hybrid", llm_fn=fake, text=txt)
    assert r.amount == 200.0                          # rules value is grounded in the text
    assert r.evidence["amount"].confidence < 0.6      # disagreement is flagged for the traveller


def test_ai_only_takes_llm_value_unchecked():
    txt = "Hotel X\nGesamtbetrag 200,00 €"
    fake = lambda text, image=None: {"category": "accommodation", "amount": 250.0, "currency": "EUR"}
    assert pipeline.process("h.txt", b"", mode="ai_only", llm_fn=fake, text=txt).amount == 250.0


def test_llm_unavailable_falls_back_to_rules(monkeypatch):
    from app.extraction import llm
    def boom(*a, **k):
        raise llm.LLMUnavailable("down")
    r = pipeline.process("x.txt", b"", mode="hybrid", llm_fn=boom, text="Taxi\nSumme 12,50 €")
    assert r.amount == 12.5 and "unavailable" in r.extractor


# ---------- rules ----------
def make_case(receipts, dep=None, ret=None):
    c = Case(application=APP, receipts=receipts)
    service.refresh(c)
    if dep:
        c.facts.departure_time, c.facts.return_time = dep, ret
        c.facts.locked += ["departure_time", "return_time"]
        service.refresh(c)
    return c


def per_diem(c):
    return {l.day: l.amount for l in c.claim.lines if l.category == "per_diem"}


def test_multi_day_per_diem_and_hotel_breakfast():
    hotel = Receipt(filename="h", category=Category.accommodation, start=datetime(2027, 3, 10),
                    end=datetime(2027, 3, 12), nights=2, amount=180.0, meals_included=MealsIncluded(breakfast=True))
    c = make_case([ticket(datetime(2027, 3, 10, 7), datetime(2027, 3, 10, 11)),
                   ticket(datetime(2027, 3, 12, 15), datetime(2027, 3, 12, 19)), hotel])
    pd = per_diem(c)
    assert pd[date(2027, 3, 10)] == 14.0
    assert pd[date(2027, 3, 11)] == 28.0 - 5.6
    assert pd[date(2027, 3, 12)] == 14.0 - 5.6
    assert any(l.category == "accommodation" and l.amount == 180.0 for l in c.claim.lines)


def test_meal_deduction_never_negative():
    c = make_case([ticket(datetime(2027, 3, 10, 7), datetime(2027, 3, 10, 11)),
                   ticket(datetime(2027, 3, 12, 15), datetime(2027, 3, 12, 19))])
    c.facts.meals_provided = {"2027-03-12": MealsIncluded(breakfast=True, lunch=True, dinner=True)}
    engine.calculate(c)
    assert per_diem(c)[date(2027, 3, 12)] == 0.0


def test_single_day_threshold():
    c = make_case([ticket(datetime(2027, 3, 10, 7), datetime(2027, 3, 10, 9)),
                   ticket(datetime(2027, 3, 10, 14), datetime(2027, 3, 10, 16))])
    assert per_diem(c)[date(2027, 3, 10)] == 14.0            # 9 h > 8 h
    c = make_case([ticket(datetime(2027, 3, 10, 7), datetime(2027, 3, 10, 9)),
                   ticket(datetime(2027, 3, 10, 12), datetime(2027, 3, 10, 14))])
    assert per_diem(c)[date(2027, 3, 10)] == 0.0             # 7 h


def test_one_day_trip_over_midnight_gets_one_allowance():
    c = make_case([ticket(datetime(2027, 3, 10, 18), datetime(2027, 3, 10, 21)),
                   ticket(datetime(2027, 3, 11, 3), datetime(2027, 3, 11, 6))])
    pd = per_diem(c)
    assert sum(pd.values()) == 14.0 and pd[date(2027, 3, 10)] == 14.0   # 6 h before vs 6 h after -> first day


def test_private_days_and_hotel_nights_excluded():
    hotel = Receipt(filename="h", category=Category.accommodation, start=datetime(2027, 3, 10),
                    end=datetime(2027, 3, 14), nights=4, amount=400.0, meals_included=MealsIncluded(breakfast=False))
    c = make_case([ticket(datetime(2027, 3, 10, 7), datetime(2027, 3, 10, 11)),
                   ticket(datetime(2027, 3, 14, 15), datetime(2027, 3, 14, 19)), hotel])
    q = next(q for q in c.questions if q.code == "private_extension")
    assert "2027-03-13" in q.options
    assert any(i.code == "private_unclear" and i.severity == "blocking" for i in c.claim.issues)
    questions.apply_answer(c, q.id, ["2027-03-13"])
    service.refresh(c)
    assert per_diem(c)[date(2027, 3, 13)] == 0.0
    acc = next(l for l in c.claim.lines if l.category == "accommodation")
    assert acc.amount == 300.0
    assert c.claim.professional_share == 0.8


def test_foreign_currency_blocks():
    r = Receipt(filename="x", category=Category.registration, amount=100, currency="USD")
    c = make_case([r])
    assert any(i.code == "foreign_currency" for i in c.claim.issues)


def test_rates_versioning():
    rules = engine.load_rules()
    rules["per_diem"]["rates"].append({"valid_from": "2027-03-01", "full_day": 30.0, "partial_day": 15.0})
    c = make_case([ticket(datetime(2027, 3, 10, 7), datetime(2027, 3, 10, 11)),
                   ticket(datetime(2027, 3, 12, 15), datetime(2027, 3, 12, 19))])
    engine.calculate(c, rules)
    assert per_diem(c)[date(2027, 3, 11)] == 30.0


def test_calculation_is_deterministic():
    c1 = make_case([ticket(datetime(2027, 3, 10, 7), datetime(2027, 3, 10, 11)),
                    ticket(datetime(2027, 3, 12, 15), datetime(2027, 3, 12, 19))])
    a = engine.calculate(c1).model_dump()
    b = engine.calculate(c1).model_dump()
    assert a == b


# ---------- API workflow ----------
TEST_PW = "test-only-password-1"


def _login(c, user, pw):
    r = c.post("/api/login", json={"username": user, "password": pw})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture()
def anon(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "EXTRACTION_MODE", "mock")
    monkeypatch.setattr(config, "DEMO_PASSWORD", TEST_PW)
    from app import auth
    from app.main import app
    auth.ensure_demo_users()
    return TestClient(app)


@pytest.fixture()
def client(anon):
    return _login(anon, "traveller", TEST_PW)


@pytest.fixture()
def hr(anon):
    from app.main import app
    return _login(TestClient(app), "hr", TEST_PW)


def test_full_workflow(client, hr):
    case = client.post("/api/demo").json()
    cid = case["id"]
    assert client.post(f"/api/cases/{cid}/submit").status_code == 422   # blocking: private days unclear

    def answer(code, value):
        q = next(q for q in case["questions"] if q["code"] == code and q["answer"] is None)
        return client.post(f"/api/cases/{cid}/answers", json={"question_id": q["id"], "answer": value}).json()

    case = answer("hotel_breakfast", True)
    case = answer("private_extension", ["2027-03-13"])
    case = answer("meals_provided", {"2027-03-11": {"lunch": True}})
    answered = {q["code"] for q in case["questions"] if q["answer"] is not None}
    assert {"hotel_breakfast", "private_extension", "meals_provided"} <= answered   # answers stay visible
    r = client.post(f"/api/cases/{cid}/submit")
    assert r.status_code == 200 and r.json()["status"] == "submitted"
    assert client.post(f"/api/cases/{cid}/review", json={"action": "reviewed"}).status_code == 403  # travellers can't review


# ---------- data protection ----------


def test_masking_removes_personal_data_keeps_claim_data():
    txt = ("Hotel X\nGast: Max Beispiel\nHerr Dr. Max Beispiel, Lindenweg 12, 34117 Kassel\n"
           "E-Mail: max@example.org Tel.: +49 30 1234567\nIBAN DE89 3704 0044 0532 0130 00\n"
           "Kreditkarte 4111 1111 1111 1111\nKundennummer 12345 \ngeb. 01.02.1985\n"
           "Anreise: 10.03.2027\nAbreise: 12.03.2027\n2 Nächte\nGesamtbetrag 200,00 €")
    m, counts = privacy.mask_text(txt, ["Max Beispiel"])
    for secret in ("Beispiel", "max@example.org", "1234567", "DE89", "4111", "Lindenweg", "01.02.1985", "12345"):
        assert secret not in m, secret
    assert "200,00" in m and "10.03.2027" in m and "12.03.2027" in m
    assert counts["NAME"] >= 2 and counts["CARD"] == 1
    r = pipeline.process("Beispiel_hotel.txt", b"", mode="rules_only", text=txt, known_names=("Max Beispiel",))
    assert r.amount == 200.0 and r.nights == 2 and "Beispiel" not in r.filename


def test_non_card_numbers_not_masked():
    m, _ = privacy.mask_text("Rechnung Nr. 44812\nICE 1001\nGesamtpreis 1.234,56 €")
    assert "44812" in m and "1.234,56" in m


def test_pseudonymisation_and_erasure(client):
    case = client.post("/api/cases", json={"traveller": "Erika Mustermann", "destination": "Köln", "purpose": "x",
                                           "planned_start": "2027-03-10", "planned_end": "2027-03-11"}).json()
    assert case["application"]["traveller"].startswith("P-")
    assert "Erika" not in str(case)
    exp = client.get(f"/api/cases/{case['id']}/export").json()
    assert exp["_traveller_real_name"] == "Erika Mustermann"
    client.delete(f"/api/cases/{case['id']}")
    assert client.get(f"/api/cases/{case['id']}").status_code == 404
    assert privacy.reidentify(case["application"]["traveller"]) is None


def test_demo_hotel_is_masked(client):
    case = client.post("/api/demo").json()
    hotel = next(r for r in case["receipts"] if r["category"] == "accommodation")
    assert "Beispiel" not in hotel["raw_text"] and "4111" not in hotel["raw_text"]
    assert hotel["amount"] == 472.0 and hotel["pii_masked"]["CARD"] == 1


def test_retention_purge(client, tmp_path):
    from datetime import datetime, timedelta

    from app import retention, store
    case = client.post("/api/demo").json()
    c = store.load(case["id"])
    for a in c.audit:
        a.at = datetime.now() - timedelta(days=400)
    store.save(c)
    assert case["id"] in retention.purge(days=180)


# ---------- access control ----------
def test_requires_login(anon):
    assert anon.get("/api/cases").status_code == 401
    assert anon.post("/api/demo").status_code == 401


def test_wrong_password(anon):
    assert anon.post("/api/login", json={"username": "hr", "password": "nope-nope"}).status_code == 401


def test_hr_review_and_no_approval(client, hr):
    case = client.post("/api/demo").json()
    cid = case["id"]
    assert hr.get(f"/api/cases/{cid}").status_code == 404          # HR can't see drafts
    for q in case["questions"]:
        if q["answer"] is None:
            ans = {"hotel_breakfast": True, "private_extension": [], "meals_provided": {}}.get(q["code"])
            case = client.post(f"/api/cases/{cid}/answers", json={"question_id": q["id"], "answer": ans}).json()
    assert client.post(f"/api/cases/{cid}/submit").status_code == 200
    assert client.post(f"/api/cases/{cid}/answers", json={"question_id": "x", "answer": 1}).status_code == 409
    assert hr.post(f"/api/cases/{cid}/review", json={"action": "approve"}).status_code == 400
    assert hr.post(f"/api/cases/{cid}/review", json={"action": "return"}).status_code == 422   # note required
    assert hr.post(f"/api/cases/{cid}/review", json={"action": "reviewed"}).json()["status"] == "reviewed"
    assert "Not an approval" in hr.get(f"/api/cases/{cid}/handover").text
    assert hr.post("/api/cases", json={"traveller": "x", "destination": "y", "purpose": "z",
                                       "planned_start": "2027-01-01", "planned_end": "2027-01-02"}).status_code == 403


def test_travellers_isolated(client, anon):
    from app.main import app
    cid = client.post("/api/demo").json()["id"]
    other = _login(TestClient(app), "traveller2", TEST_PW)
    assert other.get(f"/api/cases/{cid}").status_code == 404
    assert other.delete(f"/api/cases/{cid}").status_code == 404
    assert all(c["id"] != cid for c in other.get("/api/cases").json())


def test_upload_validation(client):
    cid = client.post("/api/cases", json={"traveller": "A B", "destination": "y", "purpose": "z",
                                          "planned_start": "2027-01-01", "planned_end": "2027-01-02"}).json()["id"]
    r = client.post(f"/api/cases/{cid}/receipts", files={"files": ("x.exe", b"MZ", "application/octet-stream")})
    assert r.status_code == 400


# ---------- knowledge base ----------
def test_kb_answers_with_citation_and_abstains(client):
    a = client.post("/api/kb/ask", json={"question": "Is a taxi reimbursed?"}).json()
    assert a["mode"] in ("generated", "extractive") and any("taxi" in s["id"] for s in a["sources"])
    b = client.post("/api/kb/ask", json={"question": "What is the weather in Munich?"}).json()
    assert b["mode"] == "abstain"


def test_claim_lines_cite_guideline(client):
    case = client.post("/api/demo").json()
    pd = next(l for l in case["claim"]["lines"] if l["category"] == "per_diem")
    assert pd["citations"] and pd["citations"][0]["id"].startswith("travel-guideline")
    assert "3." in pd["citations"][0]["title"]                      # section of the daily-allowance chapter


def test_abstention_on_unknown_words():
    from app.kb.answer import ask
    assert ask("Wann ist die Mensa geöffnet?", use_llm=False)["mode"] == "abstain"


# ---------- RAG guarantees (enforced in code, not only by prompt) ----------
def test_llm_answer_with_invented_citation_is_cleaned(monkeypatch):
    from app.kb import answer as kb
    monkeypatch.setattr(kb, "_llm", lambda p: "Taxis are paid if there is a good reason [1]. Also see [9].")
    a = kb.ask("Is a taxi reimbursed?")
    assert a["mode"] == "generated" and "[9]" not in a["answer"] and "[1]" in a["answer"]
    assert all(s["n"] == 1 for s in a["sources"])


def test_uncited_llm_answer_is_not_shown(monkeypatch):
    from app.kb import answer as kb
    monkeypatch.setattr(kb, "_llm", lambda p: "Yes, always, up to 500 EUR.")
    a = kb.ask("Is a taxi reimbursed?")
    assert a["mode"] == "extractive" and "500" not in a["answer"]


def test_llm_can_abstain(monkeypatch):
    from app.kb import answer as kb
    monkeypatch.setattr(kb, "_llm", lambda p: "NOT_IN_GUIDELINES")
    assert kb.ask("Is a taxi reimbursed?")["mode"] == "abstain"


def test_question_pii_masked_before_llm(monkeypatch):
    from app.kb import answer as kb
    seen = {}
    monkeypatch.setattr(kb, "_llm", lambda p: seen.setdefault("p", p) and "NOT_IN_GUIDELINES")
    kb.ask("My card 4111 1111 1111 1111 was charged for a taxi, is that reimbursed?")
    assert "4111" not in seen["p"]


def test_markdown_chunking_keeps_sections_and_rule_ids():
    from app.kb.ingest import chunk_markdown
    md = "# Doc\n## 1. A\nRule-ID: x.y, z\nText A.\n### 1.1 B\nText B.\n## 2. C\nText C."
    ch = chunk_markdown("d.md", md)
    assert [c.title for c in ch] == ["1. A", "1. A > 1.1 B", "2. C"]
    assert ch[0].rule_ids == ["x.y", "z"] and "Rule-ID" not in ch[0].text


def test_rule_citation_prefix_fallback():
    from app.kb.retrieve import get_index
    assert get_index().for_rule("per_diem.full_day.meal_deduction")       # exact
    assert get_index().for_rule("receipted.transport.something_new")      # falls back to receipted.transport


# ---------- OCR on a rendered image (real Tesseract) ----------
def test_ocr_pipeline_on_rendered_receipt():
    from eval.degrade import render
    txt = "Hotel Beispiel\nRechnungsdatum: 12.03.2027\nAnreise: 10.03.2027\nAbreise: 12.03.2027\n2 Nächte\nGesamtbetrag 210,00 €"
    r = pipeline.process("h.png", render(txt, 0, 1), mode="rules_only")
    assert r.amount == 210.0 and r.nights == 2


def test_timeline_days_editable(client):
    case = client.post("/api/demo").json()
    r = client.patch(f"/api/cases/{case['id']}/days", json={"private_days": ["2027-03-13"]}).json()
    pd = {l["day"]: l["amount"] for l in r["claim"]["lines"] if l["category"] == "per_diem"}
    assert pd["2027-03-13"] == 0.0 and r["facts"]["private_extension"] is True
    assert not any(q["code"] == "private_extension" and q["answer"] is None for q in r["questions"])
