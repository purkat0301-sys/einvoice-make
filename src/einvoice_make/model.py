"""Read and validate the input (a JSON header plus line items).

Everything is checked up front and *all* problems are reported at once, so a
bad file never produces half an invoice.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

CATEGORIES = ("S", "Z", "E", "AE", "K", "G", "O")
NEEDS_REASON = {"E", "AE", "K", "G", "O"}
NEEDS_SELLER_VAT = {"S", "Z", "E", "AE", "K", "G"}
_CUR = re.compile(r"^[A-Z]{3}$")
_CTRY = re.compile(r"^[A-Z]{2}$")
_UNIT = re.compile(r"^[A-Z0-9]{2,3}$")


class InvoiceError(ValueError):
    """Raised with every problem found in the input."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("; ".join(problems))


@dataclass
class Address:
    street: str = ""
    city: str = ""
    postcode: str = ""
    country: str = ""


@dataclass
class Party:
    name: str
    address: Address
    vat_id: str = ""
    legal_id: str = ""
    legal_id_scheme: str = ""
    endpoint_scheme: str = ""
    endpoint_id: str = ""
    contact_name: str = ""
    contact_phone: str = ""
    contact_email: str = ""


@dataclass
class LineAdjustment:
    """An allowance (discount) or charge on one line (BG-27 / BG-28).

    ``percent`` and ``base`` are set when it was given as a percentage of the
    line's quantity times price; ``amount`` is then that percentage, rounded.
    """

    is_charge: bool
    amount: Decimal
    reason: str = ""
    reason_code: str = ""
    percent: Decimal | None = None
    base: Decimal | None = None


@dataclass
class Line:
    description: str
    quantity: Decimal
    unit: str
    unit_price: Decimal
    category: str
    rate: Decimal
    reason: str = ""
    reason_code: str = ""
    sku: str = ""
    number: int = 0
    adjustments: list[LineAdjustment] = field(default_factory=list)


@dataclass
class Adjustment:
    """A document-level allowance (discount) or charge (e.g. freight)."""

    is_charge: bool
    amount: Decimal
    reason: str
    category: str
    rate: Decimal
    reason_code: str = ""
    exemption_reason: str = ""


@dataclass
class Invoice:
    kind: str  # "invoice" | "credit_note"
    number: str
    issue_date: dt.date
    due_date: dt.date | None
    currency: str
    seller: Party
    buyer: Party
    lines: list[Line]
    profile: str = "peppol"
    buyer_reference: str = ""
    order_reference: str = ""
    note: str = ""
    delivery_date: dt.date | None = None
    delivery_country: str = ""
    delivery_city: str = ""
    delivery_postcode: str = ""
    delivery_street: str = ""
    iban: str = ""
    bic: str = ""
    means_code: str = ""
    payment_reference: str = ""
    payment_terms: str = ""
    prepaid: Decimal = Decimal(0)
    adjustments: list[Adjustment] = field(default_factory=list)
    invoice_reference: str = ""
    invoice_reference_date: dt.date | None = None


def _dec(v: Any, what: str, problems: list[str], *, nonneg: bool = False) -> Decimal:
    if isinstance(v, bool) or v is None or (isinstance(v, str) and not v.strip()):
        problems.append(f"{what}: a number is required")
        return Decimal(0)
    try:
        d = Decimal(str(v).strip())
    except InvalidOperation:
        problems.append(f"{what}: {v!r} is not a number")
        return Decimal(0)
    if not d.is_finite():
        problems.append(f"{what}: {v!r} is not a finite number")
        return Decimal(0)
    if nonneg and d < 0:
        problems.append(f"{what}: must not be negative (got {d})")
    return d


def _date(v: Any, what: str, problems: list[str], *, required: bool) -> dt.date | None:
    if v in (None, ""):
        if required:
            problems.append(f"{what}: required")
        return None
    try:
        return dt.date.fromisoformat(str(v))
    except ValueError:
        problems.append(f"{what}: {v!r} is not an ISO date (YYYY-MM-DD)")
        return None


def _s(d: dict, key: str) -> str:
    v = d.get(key, "")
    return "" if v is None else str(v).strip()


def _party(d: Any, who: str, problems: list[str]) -> Party:
    if not isinstance(d, dict):
        problems.append(f"{who}: an object is required")
        return Party("", Address())
    a = d.get("address") or {}
    if not isinstance(a, dict):
        problems.append(f"{who}.address: an object is required")
        a = {}
    addr = Address(_s(a, "street"), _s(a, "city"), _s(a, "postcode"), _s(a, "country").upper())
    if not _s(d, "name"):
        problems.append(f"{who}.name: required")
    if not addr.country:
        problems.append(f"{who}.address.country: required (2-letter ISO code)")
    elif not _CTRY.match(addr.country):
        problems.append(f"{who}.address.country: {addr.country!r} is not a 2-letter ISO code")
    ep = d.get("endpoint") or {}
    lscheme = _s(d, "legal_id_scheme")
    if lscheme and not re.fullmatch(r"[0-9]{4}", lscheme):
        problems.append(f"{who}.legal_id_scheme: {lscheme!r} must be a 4-digit ISO 6523 ICD code such as 0106 (Dutch KvK) or 0190 (Dutch OIN)")
    if lscheme and not _s(d, "legal_id"):
        problems.append(f"{who}.legal_id_scheme: given without legal_id")
    if ep and not (isinstance(ep, dict) and _s(ep, "scheme") and _s(ep, "id")):
        problems.append(f"{who}.endpoint: needs both scheme and id")
        ep = {}
    c = d.get("contact") or {}
    return Party(
        name=_s(d, "name"),
        address=addr,
        vat_id=_s(d, "vat_id").replace(" ", ""),
        legal_id=_s(d, "legal_id"),
        legal_id_scheme=_s(d, "legal_id_scheme"),
        endpoint_scheme=_s(ep, "scheme"),
        endpoint_id=_s(ep, "id"),
        contact_name=_s(c, "name"),
        contact_phone=_s(c, "phone"),
        contact_email=_s(c, "email"),
    )


def _rate_for(cat: str, rate_raw: Any, what: str, problems: list[str]) -> Decimal:
    if cat == "S":
        r = _dec(rate_raw, f"{what}.vat_rate", problems)
        if r <= 0:
            problems.append(f"{what}: category S needs a VAT rate above 0 (use Z for zero-rated)")
        return r
    if rate_raw not in (None, "") and _dec(rate_raw, f"{what}.vat_rate", problems) != 0:
        problems.append(f"{what}: category {cat} must have VAT rate 0")
    return Decimal(0)


def _line_adjustments(r: dict, what: str, qty: Decimal, price: Decimal, problems: list[str]) -> list[LineAdjustment]:
    """Line allowances/charges from a JSON line (lists) or a CSV row (flat columns)."""
    from .calc import money  # local import: calc imports this module

    raw: list[tuple[bool, Any, str]] = []
    for key, is_charge in (("allowances", False), ("charges", True)):
        v = r.get(key)
        if v in (None, "", []):
            continue
        if not isinstance(v, list):
            problems.append(f"{what}.{key}: a list is required")
            continue
        for j, a in enumerate(v, 1):
            raw.append((is_charge, a, f"{what}.{key[:-1]} {j}"))
    for key, is_charge in (("allowance", False), ("charge", True)):  # CSV columns
        flat = {k: r.get(f"{key}{suffix}", "") for k, suffix in (("amount", ""), ("percent", "_percent"), ("reason", "_reason"), ("reason_code", "_reason_code"))}
        if any(str(x).strip() for x in flat.values() if x is not None):
            raw.append((is_charge, flat, f"{what}.{key}"))
    out = []
    for is_charge, a, w in raw:
        if not isinstance(a, dict):
            problems.append(f"{w}: an object is required")
            continue
        has_amt = a.get("amount") not in (None, "")
        has_pct = a.get("percent") not in (None, "")
        if has_amt == has_pct:
            problems.append(f"{w}: give either amount or percent (of quantity x unit_price), not {'both' if has_amt else 'neither'}")
            continue
        if not (_s(a, "reason") or _s(a, "reason_code")):
            problems.append(f"{w}: needs reason or reason_code (BR-{'44' if is_charge else '42'})")
        if has_pct:
            pct = _dec(a.get("percent"), f"{w}.percent", problems, nonneg=True)
            base = money(qty * price)
            out.append(LineAdjustment(is_charge, money(base * pct / 100), _s(a, "reason"), _s(a, "reason_code"), pct, base))
        else:
            amt = _dec(a.get("amount"), f"{w}.amount", problems, nonneg=True)
            if amt != money(amt):
                problems.append(f"{w}.amount: {amt} has more than 2 decimals")
            out.append(LineAdjustment(is_charge, money(amt), _s(a, "reason"), _s(a, "reason_code")))
    return out


def parse_lines_csv(text: str) -> list[dict]:
    """Rows of a lines CSV as dicts with lower-case, stripped headers."""
    rdr = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    rows = []
    for r in rdr:
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
        if any(row.values()):
            rows.append(row)
    return rows


def build_invoice(data: Any, csv_rows: list[dict] | None = None) -> Invoice:
    problems: list[str] = []
    if not isinstance(data, dict):
        raise InvoiceError(["the invoice file must contain a JSON object"])

    kind = _s(data, "type") or "invoice"
    if kind not in ("invoice", "credit_note"):
        problems.append(f"type: {kind!r} must be 'invoice' or 'credit_note'")
    profile = _s(data, "profile") or "peppol"
    if profile not in ("peppol", "en16931"):
        problems.append(f"profile: {profile!r} must be 'peppol' or 'en16931'")
    number = _s(data, "number")
    if not number:
        problems.append("number: required")
    issue = _date(data.get("issue_date"), "issue_date", problems, required=True)
    due = _date(data.get("due_date"), "due_date", problems, required=False)
    if issue and due and due < issue:
        problems.append("due_date: is before issue_date")
    cur = _s(data, "currency").upper()
    if not _CUR.match(cur):
        problems.append(f"currency: {cur!r} is not a 3-letter ISO code")

    seller = _party(data.get("seller"), "seller", problems)
    buyer = _party(data.get("buyer"), "buyer", problems)

    raw_lines = data.get("lines")
    if csv_rows is not None:
        raw_lines = csv_rows
    if not isinstance(raw_lines, list) or not raw_lines:
        problems.append("lines: at least one line is required (in the JSON or via --lines)")
        raw_lines = []

    lines: list[Line] = []
    for i, r in enumerate(raw_lines, 1):
        what = f"line {i}"
        if not isinstance(r, dict):
            problems.append(f"{what}: an object is required")
            continue
        desc = _s(r, "description") or _s(r, "name")
        if not desc:
            problems.append(f"{what}.description: required")
        qty = _dec(r.get("quantity"), f"{what}.quantity", problems)
        unit = (_s(r, "unit") or "C62").upper()
        if not _UNIT.match(unit):
            problems.append(f"{what}.unit: {unit!r} is not a UN/ECE Rec 20 code such as C62, HUR, KGM")
        price = _dec(r.get("unit_price"), f"{what}.unit_price", problems, nonneg=True)
        cat = (_s(r, "vat_category") or "S").upper()
        if cat not in CATEGORIES:
            problems.append(f"{what}.vat_category: {cat!r} is not one of {', '.join(CATEGORIES)}")
            cat = "S"
        rate = _rate_for(cat, r.get("vat_rate"), what, problems)
        reason = _s(r, "exemption_reason")
        code = _s(r, "exemption_code")
        if cat in NEEDS_REASON and not (reason or code):
            problems.append(f"{what}: category {cat} needs exemption_reason or exemption_code")
        adj = _line_adjustments(r, what, qty, price, problems)
        lines.append(Line(desc, qty, unit, price, cat, rate, reason, code, _s(r, "sku"), i, adj))

    adjustments: list[Adjustment] = []
    for key, is_charge in (("allowances", False), ("charges", True)):
        for j, a in enumerate(data.get(key) or [], 1):
            what = f"{key[:-1]} {j}"
            if not isinstance(a, dict):
                problems.append(f"{what}: an object is required")
                continue
            amt = _dec(a.get("amount"), f"{what}.amount", problems, nonneg=True)
            cat = (_s(a, "vat_category") or "S").upper()
            if cat not in CATEGORIES:
                problems.append(f"{what}.vat_category: {cat!r} is not one of {', '.join(CATEGORIES)}")
                cat = "S"
            rate = _rate_for(cat, a.get("vat_rate"), what, problems)
            if not (_s(a, "reason") or _s(a, "reason_code")):
                problems.append(f"{what}: needs reason or reason_code")
            ex = _s(a, "exemption_reason")
            if cat in NEEDS_REASON and not (ex or _s(a, "exemption_code")):
                problems.append(f"{what}: category {cat} needs exemption_reason")
            adjustments.append(Adjustment(is_charge, amt, _s(a, "reason"), cat, rate, _s(a, "reason_code"), ex))

    pay = data.get("payment") or {}
    deliv = data.get("delivery") or {}
    dd = _date(deliv.get("date"), "delivery.date", problems, required=False)
    dc = _s(deliv, "country").upper()
    if dc and not _CTRY.match(dc):
        problems.append(f"delivery.country: {dc!r} is not a 2-letter ISO code")
    ref_date = _date(data.get("invoice_reference_date"), "invoice_reference_date", problems, required=False)
    if ref_date and not _s(data, "invoice_reference"):
        problems.append("invoice_reference_date: given without invoice_reference")
    prepaid = _dec(data.get("prepaid", 0), "prepaid", problems, nonneg=True) if data.get("prepaid") not in (None, "") else Decimal(0)

    if problems:
        raise InvoiceError(problems)
    return Invoice(
        kind=kind, number=number, issue_date=issue, due_date=due, currency=cur,  # type: ignore[arg-type]
        seller=seller, buyer=buyer, lines=lines, profile=profile,
        buyer_reference=_s(data, "buyer_reference"), order_reference=_s(data, "order_reference"),
        note=_s(data, "note"), delivery_date=dd, delivery_country=dc,
        delivery_city=_s(deliv, "city"), delivery_postcode=_s(deliv, "postcode"), delivery_street=_s(deliv, "street"),
        iban=_s(pay, "iban").replace(" ", ""), bic=_s(pay, "bic"), means_code=_s(pay, "means_code"),
        payment_reference=_s(pay, "reference"), payment_terms=_s(pay, "terms"),
        prepaid=prepaid, adjustments=adjustments,
        invoice_reference=_s(data, "invoice_reference"), invoice_reference_date=ref_date,
    )
