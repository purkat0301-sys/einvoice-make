"""Seeded random invoice generator for the eval (input JSON dicts, not XML)."""

from __future__ import annotations

import datetime as dt
import random
from decimal import Decimal

COUNTRIES = ["FR", "ES", "AT", "BE", "PL", "IE", "FI", "PT", "CZ", "DE", "LU", "HU"]
UNITS = ["C62", "HUR", "KGM", "MTR", "LTR", "DAY", "MON", "SET", "H87"]
CURRENCIES = ["EUR", "EUR", "EUR", "USD", "GBP", "SEK", "PLN", "CHF", "CZK"]
WORDS = ["Bolt", "Cable", "Consulting", "Licence", "Freight", "Paint", "Chair", "Filter", "Pump", "Sensor", "Training", "Printing", "Cleaning", "Valve"]
RATES = ["19", "7", "21", "5.5", "20", "10", "25", "8.1", "0.5"]
SCENARIOS = [("S",), ("S",), ("S",), ("S", "Z"), ("S", "E"), ("AE",), ("K",), ("G",), ("O",), ("S", "AE"), ("Z", "E")]


def _amount(r: random.Random, lo: float, hi: float, places: int) -> str:
    return f"{r.uniform(lo, hi):.{places}f}"


def _gln(r: random.Random) -> str:
    body = [r.randint(0, 9) for _ in range(12)]
    s = sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(body))  # positions 1,3,5.. from the left weigh 1 for 13 digits
    s = sum(d * (1 if i % 2 == 0 else 3) for i, d in enumerate(body))
    return "".join(map(str, body)) + str((10 - s % 10) % 10)


def _be(r: random.Random) -> str:
    n = r.randint(10**7, 10**8 - 1)
    return f"{n}{97 - n % 97:02d}"


def _luhn(r: random.Random) -> str:
    body = [r.randint(0, 9) for _ in range(9)]
    tot = 0
    for i, d in enumerate(reversed(body)):
        d = d * 2 if i % 2 == 0 else d
        tot += d - 9 if d > 9 else d
    return "".join(map(str, body)) + str((10 - tot % 10) % 10)


def _endpoint(r: random.Random) -> dict:
    kind = r.choice(["gln", "be", "se", "kvk", "free", "free"])
    if kind == "gln":
        return {"scheme": "0088", "id": _gln(r)}
    if kind == "be":
        return {"scheme": "0208", "id": _be(r)}
    if kind == "se":
        return {"scheme": "0007", "id": _luhn(r)}
    if kind == "kvk":
        return {"scheme": "0106", "id": str(r.randint(10**7, 10**8 - 1))}
    return {"scheme": r.choice(["9930", "9957", "0204", "0060", "9925"]), "id": str(r.randint(10**8, 10**10))}


def _party(r: random.Random, country: str, name: str, with_vat: bool) -> dict:
    vat_cc = "EL" if country == "GR" else country
    p = {
        "name": name,
        "address": {"street": f"{r.randint(1, 99)} {r.choice(WORDS)} Street", "city": "Townsville", "postcode": str(r.randint(1000, 99999)), "country": country},
        "endpoint": _endpoint(r),
    }
    if with_vat:
        p["vat_id"] = f"{vat_cc}{r.randint(10**8, 10**10)}"
    if r.random() < 0.5:
        p["contact"] = {"name": "Contact Person", "email": "a@b.example", "phone": "+49 30 1234567"}
    if r.random() < 0.3:
        p["legal_id"] = str(r.randint(10**6, 10**9))
    return p


ALLOWANCE_CODES = ["95", "100", "41", "60", "104"]  # UNCL5189
CHARGE_CODES = ["FC", "AA"]  # UNCL7161


def _line_adjustments(r: random.Random, ln: dict) -> None:
    """0.2.0: line-level allowances and charges, as amounts or percentages."""
    for key, chance, codes in (("allowances", 0.25, ALLOWANCE_CODES), ("charges", 0.15, CHARGE_CODES)):
        if r.random() >= chance:
            continue
        ln[key] = []
        for _ in range(r.choice([1, 1, 2])):
            a: dict = {}
            if r.random() < 0.5:
                a["percent"] = r.choice(["10", "2.5", "33.33", "50", "0.75", "15"])
            else:
                a["amount"] = _amount(r, 0.01, 80, 2)
            pick = r.random()
            if pick < 0.4:
                a["reason"] = "Volume discount" if key == "allowances" else "Handling"
            elif pick < 0.7:
                a["reason_code"] = r.choice(codes)
            else:
                a["reason"], a["reason_code"] = "Agreed", r.choice(codes)
            ln[key].append(a)


def _dutch(r: random.Random, inv: dict) -> None:
    """0.2.0: a complete Dutch-supplier invoice (Peppol's NL-R rules apply)."""
    s = inv["seller"]
    s["address"] = {"street": "Keizersgracht 1", "city": "Amsterdam", "postcode": "1015 CJ", "country": "NL"}
    s["vat_id"] = f"NL{r.randint(10**8, 10**9 - 1)}B01"
    if r.random() < 0.6:
        s["legal_id"], s["legal_id_scheme"] = str(r.randint(10**7, 10**8 - 1)), "0106"
    else:
        s.pop("legal_id", None)
    if r.random() < 0.6:
        b = inv["buyer"]
        b["address"] = {"street": "Coolsingel 40", "city": "Rotterdam", "postcode": "3011 AD", "country": "NL"}
        if b.get("vat_id"):
            b["vat_id"] = f"NL{r.randint(10**8, 10**9 - 1)}B01"
        if r.random() < 0.5:
            b["legal_id"], b["legal_id_scheme"] = str(r.randint(10**7, 10**8 - 1)), r.choice(["0106", "0190"])
            if b["legal_id_scheme"] == "0190":
                b["legal_id"] = str(r.randint(10**19, 10**20 - 1))
        else:
            b.pop("legal_id", None)
    pay = inv.setdefault("payment", {})
    if r.random() < 0.7:
        pay.update({"iban": "NL91ABNA0417164300", "reference": inv["number"]})
        if r.random() < 0.3:
            pay["means_code"] = "30"
    else:
        pay.pop("iban", None)
        pay["means_code"] = "57"  # 30 and 58 need an account (BR-61); 49 and 59 need a mandate (R061)
    if inv["type"] == "credit_note":
        inv["invoice_reference"] = f"INV-{r.randint(1, 99999)}"


def make(seed: int) -> dict:
    r = random.Random(seed)
    sc = r.choice(SCENARIOS)
    s_cty = r.choice(COUNTRIES)
    b_cty = r.choice(COUNTRIES + ["US", "GB", "CH"]) if sc in (("G",), ("O",), ("S",), ("S", "Z")) else r.choice([c for c in COUNTRIES if c != s_cty])
    cats: list[tuple[str, str]] = []
    for c in sc:
        if c == "S":
            cats.append(("S", r.choice(RATES)))
        else:
            cats.append((c, "0"))
    if sc == ("S",) and r.random() < 0.5:
        cats.append(("S", r.choice(RATES)))
    issue = dt.date(2026, 1, 1) + dt.timedelta(days=r.randint(0, 330))
    inv: dict = {
        "type": "credit_note" if r.random() < 0.15 else "invoice",
        "number": f"{r.choice(['INV', 'RE', 'F'])}-{r.randint(1, 99999)}",
        "issue_date": issue.isoformat(),
        "currency": r.choice(CURRENCIES),
        "seller": _party(r, s_cty, "Seller & Sons <Ltd>", sc != ("O",)),
        "buyer": _party(r, b_cty, "Buyer \"Quote\" Co.", any(c in sc for c in ("AE", "K"))),
    }
    if r.random() < 0.8:
        inv["due_date"] = (issue + dt.timedelta(days=r.randint(0, 90))).isoformat()
    else:
        inv["payment"] = {"terms": "Net 30 days"}
    if r.random() < 0.6:
        inv["buyer_reference"] = f"BR-{r.randint(1, 9999)}"
    else:
        inv["order_reference"] = f"PO-{r.randint(1, 9999)}"
    if r.random() < 0.6:
        inv.setdefault("payment", {}).update({"iban": "DE89370400440532013000", "bic": "COBADEFFXXX", "reference": "ref"})
    if r.random() < 0.3:
        inv["note"] = "Thanks for your business."
    if sc == ("K",):
        inv["delivery"] = {"date": issue.isoformat(), "country": b_cty}
    reasons = {"E": "Exempt under national law", "AE": "Reverse charge", "K": "Intra-community supply", "G": "Export outside the EU", "O": "Not subject to VAT"}
    lines = []
    for _ in range(r.randint(1, 8)):
        cat, rate = r.choice(cats)
        ln = {
            "description": f"{r.choice(WORDS)} {r.choice(WORDS)}",
            "quantity": r.choice([_amount(r, 1, 1000, 0), _amount(r, 0.01, 99, 2), _amount(r, 0.001, 9, 3)]),
            "unit": r.choice(UNITS),
            "unit_price": _amount(r, 0.0001, 5000, r.choice([2, 2, 4])),
            "vat_category": cat,
            "vat_rate": rate,
        }
        if cat in reasons:
            ln["exemption_reason"] = reasons[cat]
        if r.random() < 0.2:
            ln["sku"] = f"SKU-{r.randint(1, 999)}"
        lines.append(ln)
    inv["lines"] = lines
    for key, chance in (("allowances", 0.3), ("charges", 0.25)):
        if r.random() < chance:
            inv[key] = []
            for _ in range(r.randint(1, 2)):
                cat, rate = r.choice(cats)
                a = {"amount": _amount(r, 0.5, 50, 2), "reason": "Adjustment", "vat_category": cat, "vat_rate": rate}
                if cat in reasons:
                    a["exemption_reason"] = reasons[cat]
                inv[key].append(a)
    if r.random() < 0.15:
        inv["prepaid"] = _amount(r, 0.5, 20, 2)
    if sc == ("O",):
        inv["seller"]["legal_id"] = "HRB 12345"
    if r.random() < 0.12 and sc in (("S",), ("S", "Z"), ("Z", "E"), ("S", "E")):
        # a complete domestic German invoice (Peppol's DE-R-* rules apply)
        for who in ("seller", "buyer"):
            inv[who]["address"].update({"country": "DE", "city": "Berlin", "postcode": "10115"})
        inv["seller"]["vat_id"] = "DE" + str(r.randint(10**8, 10**9 - 1))
        inv["seller"]["contact"] = {"name": "Erika Muster", "phone": "+49 30 123456", "email": "erika@muster.example"}
        inv["buyer_reference"] = "04011000-1234512345-35"
        inv.pop("order_reference", None)
        inv["payment"] = {"iban": "DE89370400440532013000", "reference": inv["number"]}
        if r.random() < 0.3:
            inv["delivery"] = {"city": "Hamburg", "postcode": "20095", "country": "DE"}
    # 0.2.0 additions draw from their own stream, so the documents of 0.1.0 seeds stay otherwise the same
    r2 = random.Random(seed * 7919 + 1)
    for ln in inv["lines"]:
        _line_adjustments(r2, ln)
    if r2.random() < 0.1:
        inv["invoice_reference"] = f"INV-{r2.randint(1, 99999)}"
        if r2.random() < 0.5:
            inv["invoice_reference_date"] = (issue - dt.timedelta(days=r2.randint(1, 200))).isoformat()
    if r2.random() < 0.12 and sc in (("S",), ("S", "Z"), ("Z", "E"), ("S", "E")) and inv["seller"]["address"]["country"] != "DE":
        _dutch(r2, inv)
    return inv
