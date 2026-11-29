import copy
import xml.etree.ElementTree as ET

from einvoice_make.model import build_invoice
from einvoice_make.ubl import CUSTOMIZATION, PEPPOL_PROFILE, to_xml

CBC = "{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}"
CAC = "{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}"
INV = "{urn:oasis:names:specification:ubl:schema:xsd:Invoice-2}"
CN = "{urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2}"


def doc(d):
    return ET.fromstring(to_xml(build_invoice(copy.deepcopy(d))))


def test_root_and_ids(base):
    r = doc(base)
    assert r.tag == INV + "Invoice"
    assert r.find(CBC + "CustomizationID").text == CUSTOMIZATION["peppol"]
    assert r.find(CBC + "ProfileID").text == PEPPOL_PROFILE
    assert r.find(CBC + "InvoiceTypeCode").text == "380"


def test_en16931_profile_has_no_profile_id(base):
    base["profile"] = "en16931"
    r = doc(base)
    assert r.find(CBC + "ProfileID") is None
    assert r.find(CBC + "CustomizationID").text == "urn:cen.eu:en16931:2017"


def test_credit_note_shape(base):
    base["type"] = "credit_note"
    r = doc(base)
    assert r.tag == CN + "CreditNote"
    assert r.find(CBC + "CreditNoteTypeCode").text == "381"
    assert r.find(CBC + "DueDate") is None  # not allowed at this level in a credit note
    assert r.findall(CAC + "CreditNoteLine") and not r.findall(CAC + "InvoiceLine")
    assert r.find(CAC + "CreditNoteLine/" + CBC + "CreditedQuantity").get("unitCode") == "C62"
    assert r.find(CAC + "PaymentMeans/" + CBC + "PaymentDueDate").text == "2026-12-29"


def test_top_level_element_order_follows_ubl(base):
    base["allowances"] = [{"amount": "1", "reason": "r", "vat_category": "S", "vat_rate": "19"}]
    base["payment"]["terms"] = "30 days"
    base["note"] = "n"
    base["order_reference"] = "PO"
    r = doc(base)
    order = [c.tag.split("}")[1] for c in r]
    expected = ["CustomizationID", "ProfileID", "ID", "IssueDate", "DueDate", "InvoiceTypeCode", "Note", "DocumentCurrencyCode", "BuyerReference",
                "OrderReference", "AccountingSupplierParty", "AccountingCustomerParty", "PaymentMeans", "PaymentTerms", "AllowanceCharge", "TaxTotal",
                "LegalMonetaryTotal", "InvoiceLine", "InvoiceLine"]
    assert order == expected


def test_amounts_have_currency_and_two_decimals(base):
    r = doc(base)
    tot = r.find(CAC + "LegalMonetaryTotal/" + CBC + "PayableAmount")
    assert tot.get("currencyID") == "EUR" and tot.text == "359.62"
    assert r.find(CAC + "TaxTotal/" + CBC + "TaxAmount").text == "57.42"


def test_unit_price_and_quantity_are_not_padded(base):
    base["lines"][0].update({"quantity": "2.500", "unit_price": "12.3400"})
    ln = doc(base).find(CAC + "InvoiceLine")
    assert ln.find(CBC + "InvoicedQuantity").text == "2.5"
    assert ln.find(CAC + "Price/" + CBC + "PriceAmount").text == "12.34"
    assert ln.find(CBC + "LineExtensionAmount").text == "30.85"


def test_xml_special_characters_are_escaped(base):
    base["seller"]["name"] = 'A & B <"C"> Ltd'
    text = to_xml(build_invoice(base))
    assert "A &amp; B &lt;" in text
    r = ET.fromstring(text)
    assert r.find(f"{CAC}AccountingSupplierParty/{CAC}Party/{CAC}PartyName/{CBC}Name").text == 'A & B <"C"> Ltd'


def test_category_o_has_no_percent(base):
    base["seller"].pop("vat_id")
    base["seller"]["legal_id"] = "123"
    base["lines"] = [{"description": "x", "quantity": "1", "unit_price": "5", "vat_category": "O", "exemption_reason": "Not subject"}]
    r = doc(base)
    cat = r.find(CAC + "InvoiceLine/" + CAC + "Item/" + CAC + "ClassifiedTaxCategory")
    assert cat.find(CBC + "ID").text == "O" and cat.find(CBC + "Percent") is None


def test_zero_rate_is_written_as_zero(base):
    base["lines"] = [{"description": "x", "quantity": "1", "unit_price": "5", "vat_category": "Z"}]
    cat = doc(base).find(CAC + "InvoiceLine/" + CAC + "Item/" + CAC + "ClassifiedTaxCategory")
    assert cat.find(CBC + "Percent").text == "0"


def test_exemption_reason_in_breakdown(base):
    base["lines"] = [{"description": "x", "quantity": "1", "unit_price": "5", "vat_category": "E", "exemption_reason": "Art. 132"}]
    sub = doc(base).find(CAC + "TaxTotal/" + CAC + "TaxSubtotal/" + CAC + "TaxCategory")
    assert sub.find(CBC + "TaxExemptionReason").text == "Art. 132"


def test_payment_means_codes(base):
    r = doc(base)
    assert r.find(CAC + "PaymentMeans/" + CBC + "PaymentMeansCode").text == "58"
    assert r.find(f"{CAC}PaymentMeans/{CAC}PayeeFinancialAccount/{CBC}ID").text == "DE89370400440532013000"
    base["payment"] = {}
    assert doc(base).find(CAC + "PaymentMeans") is None


def test_delivery_block(base):
    base["delivery"] = {"date": "2026-11-28", "country": "fr", "city": "Lyon", "postcode": "69002"}
    d = doc(base).find(CAC + "Delivery")
    assert d.find(CBC + "ActualDeliveryDate").text == "2026-11-28"
    assert d.find(f"{CAC}DeliveryLocation/{CAC}Address/{CBC}CityName").text == "Lyon"
    assert d.find(f"{CAC}DeliveryLocation/{CAC}Address/{CAC}Country/{CBC}IdentificationCode").text == "FR"


def test_no_empty_elements(base):
    for el in doc(base).iter():
        assert (el.text or "").strip() or len(el) or el.attrib, el.tag


def test_output_is_deterministic(base):
    assert to_xml(build_invoice(copy.deepcopy(base))) == to_xml(build_invoice(copy.deepcopy(base)))


def test_xml_declaration(base):
    assert to_xml(build_invoice(base)).startswith('<?xml version="1.0" encoding="UTF-8"?>\n<Invoice')


def test_namespaces_declared_once_on_root(base):
    text = to_xml(build_invoice(base))
    assert text.count("xmlns:cbc=") == 1 and text.count("xmlns:cac=") == 1
