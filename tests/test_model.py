import json

import pytest

from einvoice_make.model import InvoiceError, build_invoice, parse_lines_csv


def problems(d, rows=None):
    with pytest.raises(InvoiceError) as e:
        build_invoice(d, rows)
    return e.value.problems


def test_valid_example_parses(base):
    inv = build_invoice(base)
    assert inv.number == "INV-2026-0042" and inv.kind == "invoice" and len(inv.lines) == 2


def test_all_problems_are_reported_at_once(base):
    base["number"] = ""
    base["issue_date"] = "29/11/2026"
    base["currency"] = "euro"
    base["seller"]["name"] = ""
    base["lines"][0]["quantity"] = "abc"
    p = problems(base)
    assert len(p) >= 5
    assert any(x.startswith("number") for x in p)
    assert any("issue_date" in x and "ISO" in x for x in p)
    assert any("currency" in x for x in p)
    assert any("seller.name" in x for x in p)
    assert any("line 1.quantity" in x for x in p)


def test_not_an_object():
    assert problems([1, 2]) == ["the invoice file must contain a JSON object"]


def test_due_before_issue(base):
    base["due_date"] = "2026-01-01"
    assert any("before issue_date" in x for x in problems(base))


def test_unknown_category_and_missing_rate(base):
    base["lines"][0]["vat_category"] = "X"
    base["lines"][1]["vat_rate"] = ""
    p = problems(base)
    assert any("not one of" in x for x in p)
    assert any("above 0" in x or "number is required" in x for x in p)


def test_s_needs_positive_rate(base):
    base["lines"][0]["vat_rate"] = "0"
    assert any("category S needs a VAT rate above 0" in x for x in problems(base))


def test_non_s_rate_must_be_zero(base):
    base["lines"][0].update({"vat_category": "E", "vat_rate": "5", "exemption_reason": "r"})
    assert any("must have VAT rate 0" in x for x in problems(base))


def test_exempt_needs_reason(base):
    base["lines"][0].update({"vat_category": "E", "vat_rate": "0"})
    assert any("needs exemption_reason" in x for x in problems(base))


def test_negative_price_rejected(base):
    base["lines"][0]["unit_price"] = "-1"
    assert any("must not be negative" in x for x in problems(base))


def test_nan_and_inf_rejected(base):
    base["lines"][0]["unit_price"] = "NaN"
    base["lines"][1]["quantity"] = "Infinity"
    p = problems(base)
    assert len(p) == 2 and all("finite" in x for x in p)


def test_bool_is_not_a_number(base):
    base["lines"][0]["quantity"] = True
    assert any("number is required" in x for x in problems(base))


def test_country_must_be_two_letters(base):
    base["buyer"]["address"]["country"] = "France"
    assert any("2-letter" in x for x in problems(base))


def test_country_is_upper_cased(base):
    base["buyer"]["address"]["country"] = "fr"
    assert build_invoice(base).buyer.address.country == "FR"


def test_endpoint_needs_both_parts(base):
    base["seller"]["endpoint"] = {"scheme": "9930"}
    assert any("needs both scheme and id" in x for x in problems(base))


def test_no_lines(base):
    base["lines"] = []
    assert any("at least one line" in x for x in problems(base))


def test_csv_lines_replace_json_lines(base):
    rows = parse_lines_csv("Description,Quantity,Unit,Unit_Price,VAT_Category,VAT_Rate\nWidget,2,C62,5.00,S,19\n")
    inv = build_invoice(base, rows)
    assert len(inv.lines) == 1 and inv.lines[0].description == "Widget"


def test_csv_bom_blank_rows_and_quoted_commas():
    rows = parse_lines_csv('\ufeffdescription,quantity,unit_price\n"Support, premium",12,40\n,,\n')
    assert rows == [{"description": "Support, premium", "quantity": "12", "unit_price": "40"}]


def test_csv_defaults_unit_and_category(base):
    rows = [{"description": "x", "quantity": "1", "unit_price": "1", "vat_rate": "19"}]
    ln = build_invoice(base, rows).lines[0]
    assert ln.unit == "C62" and ln.category == "S"


def test_bad_type_and_profile(base):
    base["type"] = "proforma"
    base["profile"] = "xrechnung"
    p = problems(base)
    assert any("type" in x for x in p) and any("profile" in x for x in p)


def test_allowance_needs_reason(base):
    base["allowances"] = [{"amount": "1", "vat_category": "S", "vat_rate": "19"}]
    assert any("needs reason" in x for x in problems(base))


def test_json_roundtrip_of_example(base):
    assert build_invoice(json.loads(json.dumps(base))).currency == "EUR"
