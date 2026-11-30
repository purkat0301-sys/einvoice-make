"""Pre-checks for rules the generator cannot satisfy by construction.

Every message names the rule it comes from.  The rules are those of EN 16931
(BR-*), Peppol BIS Billing 3.0 (PEPPOL-EN16931-*, PEPPOL-COMMON-*) and the
German domestic extras (DE-R-*) that the Peppol rule set applies when seller
and buyer are both in Germany.  The eval compares this module with the
official Schematron files; see docs/EVAL.md for what is and is not covered.
"""

from __future__ import annotations

import re
from decimal import Decimal

from .calc import Totals
from .codes import VAT_PREFIXES
from .ids import be_enterprise_ok, gs1_ok, iban_ok, luhn_ok, no_orgnr_ok
from .model import NEEDS_SELLER_VAT, Invoice, Party

_EMAIL = re.compile(r"^[^@\s]+@([^@.\s]+\.)+[^@.\s]+$")

# Endpoint-identifier formats Peppol validates: scheme -> (rule id, description, predicate)
WARNING_ONLY = {"PEPPOL-COMMON-R054", "PEPPOL-COMMON-R055", "PEPPOL-COMMON-R056-1", "PEPPOL-COMMON-R057", "DE-R-019", "DE-R-027", "DE-R-028"}  # flagged "warning" by Peppol

ENDPOINT_RULES = {
    "0088": ("PEPPOL-COMMON-R040", "a GLN with a valid GS1 check digit", lambda v: v.isdigit() and gs1_ok(v)),
    "0208": ("PEPPOL-COMMON-R043", "a 10-digit Belgian enterprise number with a valid check", be_enterprise_ok),
    "0007": ("PEPPOL-COMMON-R049", "a 10-digit Swedish organisation number with a valid check digit", lambda v: len(v) == 10 and v.isdigit() and luhn_ok(v)),
    "0192": ("PEPPOL-COMMON-R041", "a 9-digit Norwegian organisation number with a valid mod-11 check", no_orgnr_ok),
    "0106": ("PEPPOL-COMMON-R054", "an 8-digit Dutch KvK number", lambda v: re.fullmatch(r"[0-9]{8}", v) is not None),
    "0190": ("PEPPOL-COMMON-R055", "a 20-digit Dutch OIN", lambda v: re.fullmatch(r"[0-9]{20}", v) is not None),
    "0217": ("PEPPOL-COMMON-R057", "a 12-digit Dutch identifier", lambda v: re.fullmatch(r"[0-9]{12}", v) is not None),
    "9944": ("PEPPOL-COMMON-R056-1", "a Dutch VAT number like NL123456789B01", lambda v: re.fullmatch(r"NL[0-9]{9}B[0-9]{2}", v) is not None),
}


def _endpoint(p: Party, who: str, rule: str, out: list[str]) -> None:
    if not (p.endpoint_scheme and p.endpoint_id):
        out.append(f"{rule}: {who}.endpoint is required for Peppol (scheme and id)")
        return
    if not re.fullmatch(r"[0-9]{4}", p.endpoint_scheme):
        out.append(f"PEPPOL-EN16931-CL008: {who}.endpoint.scheme {p.endpoint_scheme!r} must be a 4-digit Electronic Address Scheme code such as 0088, 0204 or 9930")
        return
    chk = ENDPOINT_RULES.get(p.endpoint_scheme)
    if chk and not chk[2](p.endpoint_id):
        out.append(f"{chk[0]}: {who}.endpoint.id {p.endpoint_id!r} is not {chk[1]} (scheme {p.endpoint_scheme})")


def _vat_prefix(p: Party, who: str, out: list[str]) -> None:
    if p.vat_id and p.vat_id[:2].upper() not in VAT_PREFIXES:
        out.append(f"BR-CO-09: {who}.vat_id {p.vat_id!r} must start with an ISO 3166-1 country prefix (Greece: EL)")


def _german(inv: Invoice, out: list[str]) -> None:
    s, b = inv.seller, inv.buyer
    if not s.contact_name:
        out.append("DE-R-005: seller.contact.name is required when seller and buyer are both in Germany")
    if not s.contact_phone:
        out.append("DE-R-006: seller.contact.phone is required when seller and buyer are both in Germany")
    elif sum(c.isdigit() for c in s.contact_phone) < 3:
        out.append("DE-R-027: seller.contact.phone needs at least 3 digits")
    if not s.contact_email:
        out.append("DE-R-007: seller.contact.email is required when seller and buyer are both in Germany")
    elif not _EMAIL.match(s.contact_email):
        out.append("DE-R-028: seller.contact.email must be local@domain.tld with exactly one @, no spaces, and a dot in the domain")
    if not s.address.city:
        out.append("DE-R-003: seller.address.city is required for a domestic German invoice")
    if not s.address.postcode:
        out.append("DE-R-004: seller.address.postcode is required for a domestic German invoice")
    if not b.address.city:
        out.append("DE-R-008: buyer.address.city is required for a domestic German invoice")
    if not b.address.postcode:
        out.append("DE-R-009: buyer.address.postcode is required for a domestic German invoice")
    if inv.delivery_country or inv.delivery_city or inv.delivery_postcode or inv.delivery_street:
        if not inv.delivery_city:
            out.append("DE-R-010: delivery.city is required when a delivery address is given on a domestic German invoice")
        if not inv.delivery_postcode:
            out.append("DE-R-011: delivery.postcode is required when a delivery address is given on a domestic German invoice")
    if "O" in {ln.category for ln in inv.lines} | {a.category for a in inv.adjustments}:
        out.append("DE-R-014: category O has no VAT rate, which a domestic German invoice must state (use Z or E instead)")
    if not inv.buyer_reference:
        out.append("DE-R-015: buyer_reference is required for a domestic German invoice (use the Leitweg-ID for public bodies)")
    if not (inv.iban or inv.means_code):
        out.append("DE-R-001: payment instructions (payment.iban or payment.means_code) are required for a domestic German invoice")
    if (inv.means_code == "58" or (inv.iban and not inv.means_code)) and inv.iban and not iban_ok(inv.iban):
        out.append("DE-R-019: payment.iban is not a valid IBAN (check digits)")


NL_MEANS = {"30", "48", "49", "57", "58", "59"}
NL_LEGAL_SCHEMES = {"0106", "0190"}


def payment_means_code(inv: Invoice) -> str | None:
    """The PaymentMeansCode the UBL writer emits, or None when it writes no PaymentMeans."""
    if inv.iban or inv.means_code or (inv.kind == "credit_note" and inv.due_date):
        return inv.means_code or ("58" if inv.iban else "1")
    return None


def _dutch(inv: Invoice, totals: Totals, out: list[str]) -> None:
    """Peppol's NL-R rules, which apply when the seller's address is in the Netherlands."""
    s, b = inv.seller, inv.buyer
    if inv.kind == "credit_note" and not inv.invoice_reference:
        out.append("NL-R-001: a Dutch supplier's credit note needs invoice_reference (the invoice it corrects)")
    for who, p, rule in (("seller", s, "NL-R-002"), ("buyer", b, "NL-R-004")):
        if who == "buyer" and b.address.country != "NL":
            continue
        missing = [k for k in ("street", "city", "postcode") if not getattr(p.address, k)]
        if missing:
            out.append(f"{rule}: {who}.address needs {', '.join(missing)} for a Dutch supplier" + (" and a Dutch customer" if who == "buyer" else ""))
    for who, p, rule in (("seller", s, "NL-R-003"), ("buyer", b, "NL-R-005")):
        if who == "buyer" and b.address.country != "NL":
            continue
        if p.legal_id and p.legal_id_scheme not in NL_LEGAL_SCHEMES:
            out.append(f"{rule}: {who}.legal_id needs legal_id_scheme 0106 (KvK) or 0190 (OIN) for a Dutch supplier")
    code = payment_means_code(inv)
    owed = totals.payable > 0 if inv.kind == "invoice" else totals.payable < 0
    if owed and code is None:
        out.append("NL-R-007: a Dutch supplier must give payment means (payment.iban or payment.means_code) when an amount is due")
    if code is not None and b.address.country == "NL" and code not in NL_MEANS:
        out.append(f"NL-R-008: payment means code {code} is not allowed between Dutch parties; use one of {', '.join(sorted(NL_MEANS))} (58 = SEPA credit transfer, set by payment.iban)")


def findings(inv: Invoice, totals: Totals) -> list[str]:
    out: list[str] = []
    cats = {ln.category for ln in inv.lines} | {a.category for a in inv.adjustments}
    s, b = inv.seller, inv.buyer

    _vat_prefix(s, "seller", out)
    _vat_prefix(b, "buyer", out)

    if not (s.vat_id or s.legal_id):
        out.append("BR-CO-26: the seller needs vat_id or legal_id so the buyer can identify it")
    if cats & NEEDS_SELLER_VAT and not s.vat_id:
        fam = {"K": "IC"}.get(sorted(cats & NEEDS_SELLER_VAT)[0], sorted(cats & NEEDS_SELLER_VAT)[0])
        out.append(f"BR-{fam}-02: category {', '.join(sorted(cats & NEEDS_SELLER_VAT))} needs seller.vat_id")
    if cats & {"AE", "K"} and not (b.vat_id or b.legal_id):
        out.append("BR-AE-02 / BR-IC-02: reverse-charge (AE) and intra-community (K) supplies need buyer.vat_id (or buyer.legal_id)")
    if "K" in cats:
        if not b.vat_id:
            out.append("BR-IC-02: intra-community supply (K) needs buyer.vat_id")
        if not inv.delivery_date:
            out.append("BR-IC-11: intra-community supply (K) needs delivery.date")
        if not inv.delivery_country:
            out.append("BR-IC-12: intra-community supply (K) needs delivery.country")
    for cat in sorted(cats - {"S", "Z"}):
        reasons = {(ln.reason, ln.reason_code) for ln in inv.lines if ln.category == cat} | {(a.exemption_reason, "") for a in inv.adjustments if a.category == cat and a.exemption_reason}
        if len(reasons) > 1:
            fam = {"K": "IC"}.get(cat, cat)
            out.append(f"BR-{fam}-01: category {cat} appears with {len(reasons)} different exemption reasons; the standard allows one breakdown (and so one reason) per category")
    if "O" in cats:
        if cats != {"O"}:
            out.append("BR-O-11..14: category O (not subject to VAT) cannot be mixed with other VAT categories")
        if s.vat_id or b.vat_id:
            out.append("BR-O-02: with category O neither seller.vat_id nor buyer.vat_id may be given")

    code = payment_means_code(inv)
    if code in ("30", "58") and not inv.iban:
        out.append(f"BR-61: payment means code {code} (credit transfer) needs payment.iban")
    if inv.profile == "peppol" and code in ("49", "59"):
        out.append(f"PEPPOL-EN16931-R061: payment means code {code} (direct debit) needs a mandate reference, which this tool does not write; use 58 with payment.iban or 57")
    if inv.profile == "peppol":
        _endpoint(s, "seller", "PEPPOL-EN16931-R020", out)
        _endpoint(b, "buyer", "PEPPOL-EN16931-R010", out)
        if not (inv.buyer_reference or inv.order_reference):
            out.append("PEPPOL-EN16931-R003: buyer_reference or order_reference is required")
        if s.address.country == "DE" and b.address.country == "DE":
            _german(inv, out)
        if s.address.country == "NL":
            _dutch(inv, totals, out)
    return out


def _is_warning(msg: str) -> bool:
    return msg.split(":")[0] in WARNING_ONLY


def preflight(inv: Invoice, totals: Totals) -> list[str]:
    """Problems that make a validator reject the document (flag "fatal"); the build refuses them."""
    return [m for m in findings(inv, totals) if not _is_warning(m)]


def advisories(inv: Invoice, totals: Totals) -> list[str]:
    """Warnings: Peppol rules flagged "warning", and standard text the UBL Schematron does not check."""
    out = [m for m in findings(inv, totals) if _is_warning(m)]
    if totals.payable > 0 and not (inv.due_date or inv.payment_terms):
        out.append("BR-CO-25 (EN 16931 text; not enforced by the UBL Schematron): an amount due should come with due_date or payment.terms")
    return out
