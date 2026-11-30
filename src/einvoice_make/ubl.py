"""Serialise an :class:`Invoice` as UBL 2.1 (Invoice or CreditNote).

Element order follows the UBL 2.1 XSD sequence, which validators enforce.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from decimal import Decimal

from .calc import Totals, compute, money
from .model import Invoice

NS_CBC = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
NS_CAC = "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
NS_INV = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
NS_CN = "urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2"

CUSTOMIZATION = {
    "peppol": "urn:cen.eu:en16931:2017#compliant#urn:fdc:peppol.eu:2017:poacc:billing:3.0",
    "en16931": "urn:cen.eu:en16931:2017",
}
PEPPOL_PROFILE = "urn:fdc:peppol.eu:2017:poacc:billing:01:1.0"


def _q(ns: str, tag: str) -> str:
    return f"{{{ns}}}{tag}"


def _amt(d: Decimal) -> str:
    return format(d, "f")


def _plain(d: Decimal) -> str:
    """A decimal without exponent or trailing zeros (``2.50`` -> ``2.5``)."""
    s = format(d, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s or "0"


class _B:
    def __init__(self, parent: ET.Element | None, tag: str, ns: str):
        self.e = ET.Element(_q(ns, tag)) if parent is None else ET.SubElement(parent, _q(ns, tag))

    def c(self, tag: str) -> "_B":
        return _B(self.e, tag, NS_CAC)

    def b(self, tag: str, text: str, **attrs: str) -> ET.Element:
        el = ET.SubElement(self.e, _q(NS_CBC, tag))
        el.text = text
        for k, v in attrs.items():
            el.set(k, v)
        return el


def _tax_cat(parent: _B, cat: str, rate: Decimal, reason: str, code: str, tag: str = "TaxCategory") -> None:
    t = parent.c(tag)
    t.b("ID", cat)
    if cat != "O":  # "not subject to VAT" carries no rate (BR-O-05..07)
        t.b("Percent", _plain(rate) if rate else "0")
    if code:
        t.b("TaxExemptionReasonCode", code)
    if reason:
        t.b("TaxExemptionReason", reason)
    t.c("TaxScheme").b("ID", "VAT")


def _party(parent: _B, tag: str, p, *, is_seller: bool) -> None:
    pt = parent.c(tag).c("Party")
    if p.endpoint_scheme:
        pt.b("EndpointID", p.endpoint_id, schemeID=p.endpoint_scheme)
    pt.c("PartyName").b("Name", p.name)
    a = pt.c("PostalAddress")
    if p.address.street:
        a.b("StreetName", p.address.street)
    if p.address.city:
        a.b("CityName", p.address.city)
    if p.address.postcode:
        a.b("PostalZone", p.address.postcode)
    a.c("Country").b("IdentificationCode", p.address.country)
    if p.vat_id:
        ts = pt.c("PartyTaxScheme")
        ts.b("CompanyID", p.vat_id)
        ts.c("TaxScheme").b("ID", "VAT")
    le = pt.c("PartyLegalEntity")
    le.b("RegistrationName", p.name)
    if p.legal_id:
        if p.legal_id_scheme:
            le.b("CompanyID", p.legal_id, schemeID=p.legal_id_scheme)
        else:
            le.b("CompanyID", p.legal_id)
    if p.contact_name or p.contact_phone or p.contact_email:
        ct = pt.c("Contact")
        if p.contact_name:
            ct.b("Name", p.contact_name)
        if p.contact_phone:
            ct.b("Telephone", p.contact_phone)
        if p.contact_email:
            ct.b("ElectronicMail", p.contact_email)


def to_element(inv: Invoice, totals: Totals | None = None) -> ET.Element:
    t = totals or compute(inv)
    credit = inv.kind == "credit_note"
    root = _B(None, "CreditNote" if credit else "Invoice", NS_CN if credit else NS_INV)
    cur = inv.currency

    root.b("CustomizationID", CUSTOMIZATION[inv.profile])
    if inv.profile == "peppol":
        root.b("ProfileID", PEPPOL_PROFILE)
    root.b("ID", inv.number)
    root.b("IssueDate", inv.issue_date.isoformat())
    if not credit and inv.due_date:
        root.b("DueDate", inv.due_date.isoformat())
    root.b("CreditNoteTypeCode" if credit else "InvoiceTypeCode", "381" if credit else "380")
    if inv.note:
        root.b("Note", inv.note)
    root.b("DocumentCurrencyCode", cur)
    if inv.buyer_reference:
        root.b("BuyerReference", inv.buyer_reference)
    if inv.order_reference:
        root.c("OrderReference").b("ID", inv.order_reference)
    if inv.invoice_reference:
        ref = root.c("BillingReference").c("InvoiceDocumentReference")
        ref.b("ID", inv.invoice_reference)
        if inv.invoice_reference_date:
            ref.b("IssueDate", inv.invoice_reference_date.isoformat())

    _party(root, "AccountingSupplierParty", inv.seller, is_seller=True)
    _party(root, "AccountingCustomerParty", inv.buyer, is_seller=False)

    has_addr = inv.delivery_country or inv.delivery_city or inv.delivery_postcode or inv.delivery_street
    if inv.delivery_date or has_addr:
        d = root.c("Delivery")
        if inv.delivery_date:
            d.b("ActualDeliveryDate", inv.delivery_date.isoformat())
        if has_addr:
            da = d.c("DeliveryLocation").c("Address")
            if inv.delivery_street:
                da.b("StreetName", inv.delivery_street)
            if inv.delivery_city:
                da.b("CityName", inv.delivery_city)
            if inv.delivery_postcode:
                da.b("PostalZone", inv.delivery_postcode)
            if inv.delivery_country:
                da.c("Country").b("IdentificationCode", inv.delivery_country)

    if inv.iban or inv.means_code or (credit and inv.due_date):
        pm = root.c("PaymentMeans")
        pm.b("PaymentMeansCode", inv.means_code or ("58" if inv.iban else "1"))
        if credit and inv.due_date:
            pm.b("PaymentDueDate", inv.due_date.isoformat())
        if inv.payment_reference:
            pm.b("PaymentID", inv.payment_reference)
        if inv.iban:
            acct = pm.c("PayeeFinancialAccount")
            acct.b("ID", inv.iban)
            if inv.bic:
                acct.c("FinancialInstitutionBranch").b("ID", inv.bic)
    if inv.payment_terms:
        root.c("PaymentTerms").b("Note", inv.payment_terms)

    for a in inv.adjustments:
        ac = root.c("AllowanceCharge")
        ac.b("ChargeIndicator", "true" if a.is_charge else "false")
        if a.reason_code:
            ac.b("AllowanceChargeReasonCode", a.reason_code)
        if a.reason:
            ac.b("AllowanceChargeReason", a.reason)
        ac.b("Amount", _amt(money(a.amount)), currencyID=cur)
        _tax_cat(ac, a.category, a.rate, "", "")

    tt = root.c("TaxTotal")
    tt.b("TaxAmount", _amt(t.tax), currencyID=cur)
    for bd in t.breakdowns:
        st = tt.c("TaxSubtotal")
        st.b("TaxableAmount", _amt(bd.taxable), currencyID=cur)
        st.b("TaxAmount", _amt(bd.tax), currencyID=cur)
        _tax_cat(st, bd.category, bd.rate, bd.reason, bd.reason_code)

    lm = root.c("LegalMonetaryTotal")
    lm.b("LineExtensionAmount", _amt(t.sum_lines), currencyID=cur)
    lm.b("TaxExclusiveAmount", _amt(t.net), currencyID=cur)
    lm.b("TaxInclusiveAmount", _amt(t.gross), currencyID=cur)
    if t.allowances:
        lm.b("AllowanceTotalAmount", _amt(t.allowances), currencyID=cur)
    if t.charges:
        lm.b("ChargeTotalAmount", _amt(t.charges), currencyID=cur)
    if t.prepaid:
        lm.b("PrepaidAmount", _amt(t.prepaid), currencyID=cur)
    lm.b("PayableAmount", _amt(t.payable), currencyID=cur)

    for ln, net in zip(inv.lines, t.line_nets):
        li = root.c("CreditNoteLine" if credit else "InvoiceLine")
        li.b("ID", str(ln.number))
        li.b("CreditedQuantity" if credit else "InvoicedQuantity", _plain(ln.quantity), unitCode=ln.unit)
        li.b("LineExtensionAmount", _amt(net), currencyID=cur)
        for a in ln.adjustments:  # no TaxCategory: a line allowance/charge takes the line's VAT category
            ac = li.c("AllowanceCharge")
            ac.b("ChargeIndicator", "true" if a.is_charge else "false")
            if a.reason_code:
                ac.b("AllowanceChargeReasonCode", a.reason_code)
            if a.reason:
                ac.b("AllowanceChargeReason", a.reason)
            if a.percent is not None:
                ac.b("MultiplierFactorNumeric", _plain(a.percent) if a.percent else "0")
            ac.b("Amount", _amt(a.amount), currencyID=cur)
            if a.base is not None:
                ac.b("BaseAmount", _amt(a.base), currencyID=cur)
        it = li.c("Item")
        it.b("Name", ln.description)
        if ln.sku:
            it.c("SellersItemIdentification").b("ID", ln.sku)
        _tax_cat(it, ln.category, ln.rate, "", "", tag="ClassifiedTaxCategory")
        li.c("Price").b("PriceAmount", _plain(ln.unit_price) if ln.unit_price else "0", currencyID=cur)
    return root.e


def to_xml(inv: Invoice, totals: Totals | None = None) -> str:
    ET.register_namespace("cbc", NS_CBC)
    ET.register_namespace("cac", NS_CAC)
    ET.register_namespace("", NS_CN if inv.kind == "credit_note" else NS_INV)
    root = to_element(inv, totals)
    ET.indent(root, space="  ")
    body = ET.tostring(root, encoding="unicode")
    return f'<?xml version="1.0" encoding="UTF-8"?>\n{body}\n'
