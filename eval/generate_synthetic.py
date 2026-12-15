"""Generate a synthetic, anonymised test dataset of business trips.

Each trip gets: application.json, receipt files (.txt and optionally .png
rendered images to exercise OCR), and ground_truth.json with the correct
field values. No real personal data is used.

    python -m eval.generate_synthetic --trips 20 --images --out eval/data
"""
from __future__ import annotations

import argparse
import json
import random
from datetime import date, datetime, timedelta
from pathlib import Path

CITIES = ["München Hbf", "Hamburg Hbf", "Köln Hbf", "Frankfurt(Main)Hbf", "Leipzig Hbf",
          "Dresden Hbf", "Stuttgart Hbf", "Hannover Hbf", "Bremen Hbf", "Nürnberg Hbf"]
HOTELS = ["Hotel Am Markt", "Stadthotel Nord", "Conference Inn", "Hotel Lindenhof", "Parkhotel Mitte"]
NAMES = FAKE_GUESTS_APP = ["Erika Mustermann", "Jonas Beispiel", "Lena Probe", "Paul Platzhalter"]
PURPOSES = ["Konferenzteilnahme", "Projekttreffen", "Workshop", "Gutachtersitzung"]


def de(x: float) -> str:
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def train_ticket(rng, d: datetime, frm: str, to: str, price: float, variant: int) -> str:
    arr = d + timedelta(hours=rng.randint(3, 6), minutes=rng.choice([0, 7, 15, 23, 38, 51]))
    if variant == 0:
        txt = f"""RailCo
Online-Ticket
Fahrkarte Flexpreis 2. Klasse
Ausgestellt am {(d - timedelta(days=rng.randint(3, 20))):%d.%m.%Y}
Hinfahrt am {d:%d.%m.%Y}
ab {d:%H:%M} Kassel Hbf
an {arr:%H:%M} {to}
ICE {rng.randint(500, 1999)}
Gesamtpreis {de(price)} €
MwSt 7%: {de(price * 0.07 / 1.07)} €"""
    else:
        txt = f"""RailCo Fernverkehr GmbH
Ihre Reiseverbindung
Datum: {d:%d.%m.%Y}
Abfahrt {d:%H:%M} {frm}
Ankunft {arr:%H:%M} {to}
Zug ICE {rng.randint(500, 1999)}, 2. Kl.
Summe: {de(price)} EUR"""
    return txt, arr


FAKE_GUESTS = ["Erika Mustermann", "Jonas Beispiel", "Lena Probe", "Paul Platzhalter"]


def hotel_invoice(rng, name, ci: date, nights: int, rate: float, breakfast: str, guest: str = "") -> tuple[str, float]:
    co = ci + timedelta(nights)
    guest = guest or rng.choice(FAKE_GUESTS)
    lines = [name, "Musterstraße 1, 00000 Musterstadt", f"Rechnung Nr. {rng.randint(10000, 99999)}",
             f"Gast: {guest}", f"E-Mail: {guest.split()[0].lower()}@example.org",
             f"Rechnungsdatum: {co:%d.%m.%Y}", f"Anreise: {ci:%d.%m.%Y}", f"Abreise: {co:%d.%m.%Y}"]
    total = rate * nights
    if breakfast == "included":
        lines.append(f"{nights} Nächte Einzelzimmer inkl. Frühstück à {de(rate)} €")
    elif breakfast == "billed":
        lines.append(f"{nights} Nächte Einzelzimmer à {de(rate)} €")
        lines.append(f"Frühstück {nights} x 15,00 €")
        total += 15 * nights
    elif breakfast == "excluded":
        lines.append(f"{nights} Nächte Einzelzimmer ohne Frühstück à {de(rate)} €")
    else:  # unknown: not stated
        lines.append(f"{nights} Nächte Einzelzimmer à {de(rate)} €")
    lines += [f"Zwischensumme {de(total / 1.07)} €", f"Gesamtbetrag {de(total)} €",
              "Bezahlt mit Kreditkarte 4111 1111 1111 1111", "Vielen Dank für Ihren Aufenthalt"]
    return "\n".join(lines), total


def simple(vendor, d: date, label, amount, extra="") -> str:
    return f"{vendor}\nDatum: {d:%d.%m.%Y}\n{extra}\n{label} {de(amount)} €".replace("\n\n", "\n")


def make_trip(rng: random.Random, i: int) -> dict:
    start = date(2027, 1, 11) + timedelta(days=rng.randint(0, 300))
    length = rng.choice([1, 2, 3, 3, 4])
    end = start + timedelta(length - 1)
    city = rng.choice(CITIES)
    private_after = rng.random() < 0.2 and length > 1
    actual_end = end + timedelta(2) if private_after else end
    app = {"traveller": rng.choice(NAMES), "destination": city.replace(" Hbf", "").replace("(Main)", " am Main"),
           "purpose": rng.choice(PURPOSES), "planned_start": start.isoformat(), "planned_end": end.isoformat(),
           "approved_transport": ["train"], "private_extension_declared": False}
    receipts, truth = {}, {}
    dep = datetime(start.year, start.month, start.day, rng.randint(6, 10), rng.choice([2, 12, 28, 34, 49]))
    price = round(rng.uniform(29, 149), 2)
    txt, arr = train_ticket(rng, dep, "Kassel Hbf", city, price, rng.randint(0, 1))
    receipts["ticket_out.txt"] = txt
    truth["ticket_out.txt"] = {"category": "transport", "amount": price, "start": dep.isoformat(timespec="minutes"),
                               "end": arr.isoformat(timespec="minutes"), "to_location": city}
    back = datetime(actual_end.year, actual_end.month, actual_end.day, rng.randint(14, 19), rng.choice([5, 17, 33, 46]))
    price2 = round(rng.uniform(29, 149), 2)
    txt, arr2 = train_ticket(rng, back, city, "Kassel Hbf", price2, rng.randint(0, 1))
    if "ab " in txt:
        txt = txt.replace(f"ab {back:%H:%M} Kassel Hbf", f"ab {back:%H:%M} {city}").replace(f"an {arr2:%H:%M} {city}", f"an {arr2:%H:%M} Kassel Hbf")
        txt = txt.replace("Hinfahrt", "Rückfahrt")
    receipts["ticket_back.txt"] = txt
    truth["ticket_back.txt"] = {"category": "transport", "amount": price2, "start": back.isoformat(timespec="minutes"),
                                "end": arr2.isoformat(timespec="minutes"), "to_location": "Kassel Hbf"}
    nights = (actual_end - start).days
    if nights > 0:
        bf = rng.choice(["included", "billed", "excluded", "unknown"])
        rate = round(rng.uniform(69, 139), 0)
        txt, total = hotel_invoice(rng, rng.choice(HOTELS), start, nights, rate, bf, guest=app["traveller"])
        receipts["hotel.txt"] = txt
        truth["hotel.txt"] = {"category": "accommodation", "amount": round(total, 2), "nights": nights,
                              "start": start.isoformat(), "end": actual_end.isoformat(),
                              "meals.breakfast": {"included": True, "billed": True, "excluded": False, "unknown": None}[bf]}
    if rng.random() < 0.6:
        fee = rng.choice([80.0, 120.0, 150.0, 250.0])
        receipts["registration.txt"] = simple("Fachkonferenz e.V.", start - timedelta(30), "Teilnahmegebühr gesamt", fee,
                                              "Rechnung Teilnahmegebühr")
        truth["registration.txt"] = {"category": "registration", "amount": fee,
                                     "doc_date": (start - timedelta(30)).isoformat()}
    if rng.random() < 0.5:
        a = rng.choice([3.50, 8.80, 9.90])
        receipts["local.txt"] = simple("City Transit", start, "Tageskarte Preis", a)
        truth["local.txt"] = {"category": "local_transport", "amount": a, "doc_date": start.isoformat()}
    if rng.random() < 0.4:
        a = round(rng.uniform(15, 45), 2)
        receipts["restaurant.txt"] = simple("Restaurant Zur Linde", start, "Summe", a, "Speisen und Getränke")
        truth["restaurant.txt"] = {"category": "meal", "amount": a, "doc_date": start.isoformat()}
    return {"id": f"trip_{i:03d}", "application": app, "receipts": receipts, "truth": truth,
            "private_days": [(end + timedelta(k)).isoformat() for k in (1, 2)] if private_after else []}


def render_png(text: str, path: Path, rng: random.Random) -> None:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    font = None
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "/usr/share/fonts/TTF/DejaVuSansMono.ttf"):
        try:
            font = ImageFont.truetype(f, 22)
            break
        except OSError:
            continue
    font = font or ImageFont.load_default()
    lines = text.splitlines()
    img = Image.new("L", (900, 60 + 34 * len(lines)), 255)
    d = ImageDraw.Draw(img)
    for k, line in enumerate(lines):
        d.text((30, 30 + 34 * k), line, fill=rng.randint(0, 60), font=font)
    img = img.rotate(rng.uniform(-1.2, 1.2), fillcolor=255, expand=True)
    if rng.random() < 0.5:
        img = img.filter(ImageFilter.GaussianBlur(0.6))
    img.save(path)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trips", type=int, default=20)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--images", action="store_true", help="also render receipts as PNG for OCR tests")
    ap.add_argument("--out", default="eval/data")
    a = ap.parse_args()
    rng = random.Random(a.seed)
    out = Path(a.out)
    for i in range(a.trips):
        t = make_trip(rng, i)
        d = out / t["id"]
        d.mkdir(parents=True, exist_ok=True)
        (d / "application.json").write_text(json.dumps(t["application"], indent=2, ensure_ascii=False), encoding="utf-8")
        truth = {}
        for name, txt in t["receipts"].items():
            (d / name).write_text(txt, encoding="utf-8")
            truth[name] = t["truth"][name]
            if a.images:
                png = name.replace(".txt", ".png")
                render_png(txt, d / png, rng)
                truth[png] = t["truth"][name]
        (d / "ground_truth.json").write_text(json.dumps({"receipts": truth, "private_days": t["private_days"]},
                                                        indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {a.trips} trips to {out}")


if __name__ == "__main__":
    main()
