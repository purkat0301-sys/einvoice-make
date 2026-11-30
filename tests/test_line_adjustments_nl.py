import copy
import json
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path

import pytest

from einvoice_make.calc import compute
from einvoice_make.model import InvoiceError, build_invoice, parse_lines_csv
from einvoice_make.rules import preflight
from einvoice_make.ubl import to_xml

ROOT = Path(__file__).resolve().parents[1]
CBC = "{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}"
CAC = "{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}"


@pytest.fixture
def nl():
    return json.loads((ROOT / "examples" / "invoice-nl.json").read_text())


def ids(d):
    inv = build_invoice(copy.deepcopy(d))
    return {m.split(":")[0] for m in preflight(inv, compute(inv))}


def test_line_nets_include_line_allowances_and_charges(nl):
    t = compute(build_invoice(nl))
    assert t.line_nets == [Decimal("536.40"), Decimal("125.00"), Decimal("90.00")]
    assert t.sum_lines == Decimal("751.40") and t.allowances == 0 and t.charges == 0  # document level stays separate
    by_rate = {b.rate: (b.taxable, b.tax) for b in t.breakdowns}
    assert by_rate[Decimal("21")] == (Decimal("661.40"), Decimal("138.89"))
    assert by_rate[Decimal("9")] == (Decimal("90.00"), Decimal("8.10"))


def test_percent_is_of_quantity_times_price_and_rounded(base):
    base["lines"][0]["allowances"] = [{"percent": "33.33", "reason": "Promo"}]  # 3 x 89.90 = 269.70
    ln = build_invoice(base).lines[0]
    a = ln.adjustments[0]
    assert (a.base, a.percent, a.amount) == (Decimal("269.70"), Decimal("33.33"), Decimal("89.89"))


def test_xml_order_and_fields(nl):
    root = ET.fromstring(to_xml(build_invoice(nl)))
    line = root.findall(CAC + "InvoiceLine")[0]
    tags = [c.tag.split("}")[1] for c in line]
    assert tags.index("LineExtensionAmount") < tags.index("AllowanceCharge") < tags.index("Item")
    ac = line.find(CAC + "AllowanceCharge")
    assert [c.tag.split("}")[1] for c in ac] == ["ChargeIndicator", "AllowanceChargeReasonCode", "AllowanceChargeReason", "MultiplierFactorNumeric", "Amount", "BaseAmount"]
    assert ac.find(CAC + "TaxCategory") is None
    le = root.find(f"{CAC}AccountingSupplierParty/{CAC}Party/{CAC}PartyLegalEntity/{CBC}CompanyID")
    assert le.get("schemeID") == "0106"


def test_credit_note_line_allowance_goes_before_item(base):
    base["type"] = "credit_note"
    base["lines"][0]["charges"] = [{"amount": "5", "reason": "Restocking"}]
    root = ET.fromstring(to_xml(build_invoice(base)))
    tags = [c.tag.split("}")[1] for c in root.findall(CAC + "CreditNoteLine")[0]]
    assert tags.index("AllowanceCharge") < tags.index("Item")


@pytest.mark.parametrize("adj, msg", [
    ({"reason": "x"}, "either amount or percent"),
    ({"amount": "1", "percent": "5", "reason": "x"}, "not both"),
    ({"amount": "1"}, "BR-42"),
    ({"amount": "-1", "reason": "x"}, "negative"),
    ({"amount": "1.005", "reason": "x"}, "more than 2 decimals"),
])
def test_bad_line_allowances_are_refused(base, adj, msg):
    base["lines"][0]["allowances"] = [adj]
    with pytest.raises(InvoiceError) as e:
        build_invoice(base)
    assert any(msg in p for p in e.value.problems)


def test_csv_columns_for_one_allowance_and_one_charge(base):
    rows = parse_lines_csv("description,quantity,unit_price,vat_rate,allowance_percent,allowance_reason,charge,charge_reason_code\n"
                           "Widget,10,2.00,19,5,Promo,,\nGadget,1,50,19,,,4.50,FC\n")
    inv = build_invoice(base, rows)
    a, c = inv.lines[0].adjustments, inv.lines[1].adjustments
    assert [(x.is_charge, x.amount) for x in a] == [(False, Decimal("1.00"))]
    assert [(x.is_charge, x.amount, x.reason_code) for x in c] == [(True, Decimal("4.50"), "FC")]
    assert compute(inv).line_nets == [Decimal("19.00"), Decimal("54.50")]


def test_dutch_example_is_clean(nl):
    assert ids(nl) == set()


def test_nl_supplier_address_and_legal_scheme(nl):
    nl["seller"]["address"].pop("street")
    nl["seller"]["legal_id_scheme"] = "0002"
    assert {"NL-R-002", "NL-R-003"} <= ids(nl)


def test_nl_buyer_rules_only_for_dutch_buyer(nl):
    nl["buyer"]["address"].pop("postcode")
    nl["buyer"].pop("legal_id_scheme")
    assert {"NL-R-004", "NL-R-005"} <= ids(nl)
    nl["buyer"]["address"] = {"city": "Lyon", "country": "FR"}
    nl["buyer"]["vat_id"] = "FR12345678901"
    assert not ids(nl) & {"NL-R-004", "NL-R-005"}


def test_nl_payment_means(nl):
    nl["payment"] = {"terms": "Net 30"}
    assert "NL-R-007" in ids(nl)
    nl["payment"] = {"means_code": "1"}
    assert "NL-R-008" in ids(nl)
    nl["payment"] = {"means_code": "57"}
    assert not ids(nl) & {"NL-R-007", "NL-R-008"}


def test_nl_credit_note_needs_invoice_reference(nl):
    nl["type"] = "credit_note"
    assert "NL-R-001" in ids(nl)
    nl["invoice_reference"] = "NL-2026-0100"
    nl["invoice_reference_date"] = "2026-11-01"
    assert "NL-R-001" not in ids(nl)
    root = ET.fromstring(to_xml(build_invoice(nl)))
    ref = root.find(f"{CAC}BillingReference/{CAC}InvoiceDocumentReference")
    assert ref.find(CBC + "ID").text == "NL-2026-0100" and ref.find(CBC + "IssueDate").text == "2026-11-01"


def test_rules_not_applied_outside_peppol_or_outside_nl(nl, base):
    nl["profile"] = "en16931"
    nl.pop("payment")
    assert "NL-R-007" not in ids(nl)
    base.pop("payment")
    assert "NL-R-007" not in ids(base)


def test_payment_means_needing_account_or_mandate(base):
    base["payment"] = {"means_code": "30"}
    assert "BR-61" in ids(base)
    base["payment"] = {"means_code": "49", "iban": "DE89370400440532013000"}
    assert "PEPPOL-EN16931-R061" in ids(base)


@pytest.mark.parametrize("bad", ["KVK", "106"])
def test_legal_scheme_format(base, bad):
    base["seller"]["legal_id"], base["seller"]["legal_id_scheme"] = "12345678", bad
    with pytest.raises(InvoiceError):
        build_invoice(base)


def test_reference_date_without_reference_is_refused(base):
    base["invoice_reference_date"] = "2026-01-01"
    with pytest.raises(InvoiceError):
        build_invoice(base)
