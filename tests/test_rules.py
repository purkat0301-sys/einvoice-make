import copy

import pytest

from einvoice_make.calc import compute
from einvoice_make.model import build_invoice
from einvoice_make.rules import advisories, findings, preflight


def run(d):
    inv = build_invoice(copy.deepcopy(d))
    return preflight(inv, compute(inv)), advisories(inv, compute(inv))


def ids(msgs):
    return {m.split(":")[0] for m in msgs}


def test_valid_example_is_clean(base):
    errs, warns = run(base)
    assert errs == [] and warns == []


def test_vat_prefix(base):
    base["seller"]["vat_id"] = "ZZ123456789"
    assert "BR-CO-09" in ids(run(base)[0])
    base["seller"]["vat_id"] = "EL123456789"
    assert "BR-CO-09" not in ids(run(base)[0])


def test_seller_identifier_needed(base):
    base["seller"].pop("vat_id")
    base["lines"] = [{"description": "x", "quantity": "1", "unit_price": "1", "vat_category": "O", "exemption_reason": "r"}]
    assert "BR-CO-26" in ids(run(base)[0])
    base["seller"]["legal_id"] = "HRB 1"
    assert "BR-CO-26" not in ids(run(base)[0])


def test_category_needs_seller_vat(base):
    base["seller"].pop("vat_id")
    errs = run(base)[0]
    assert "BR-S-02" in ids(errs)


def test_reverse_charge_needs_buyer_vat(base):
    base["lines"] = [{"description": "x", "quantity": "1", "unit_price": "1", "vat_category": "AE", "exemption_reason": "Reverse charge"}]
    base["buyer"].pop("vat_id")
    assert any(m.startswith("BR-AE-02") for m in run(base)[0])


def test_intra_community_needs_delivery(base):
    base["lines"] = [{"description": "x", "quantity": "1", "unit_price": "1", "vat_category": "K", "exemption_reason": "IC supply"}]
    got = ids(run(base)[0])
    assert {"BR-IC-11", "BR-IC-12"} <= got
    base["delivery"] = {"date": "2026-11-01", "country": "FR"}
    assert not ({"BR-IC-11", "BR-IC-12"} & ids(run(base)[0]))


def test_category_o_rules(base):
    base["lines"][0].update({"vat_category": "O", "vat_rate": "0", "exemption_reason": "x"})
    got = ids(run(base)[0])
    assert "BR-O-11..14" in got and "BR-O-02" in got


def test_two_reasons_one_category(base):
    base["lines"] = [{"description": "x", "quantity": "1", "unit_price": "1", "vat_category": "E", "exemption_reason": r} for r in ("a", "b")]
    assert "BR-E-01" in ids(run(base)[0])


def test_peppol_endpoints_required(base):
    base["seller"].pop("endpoint")
    base["buyer"].pop("endpoint")
    assert {"PEPPOL-EN16931-R020", "PEPPOL-EN16931-R010"} <= ids(run(base)[0])


def test_en16931_profile_skips_peppol_rules(base):
    base["profile"] = "en16931"
    base["seller"].pop("endpoint")
    base.pop("buyer_reference")
    assert run(base)[0] == []


def test_endpoint_scheme_must_be_numeric(base):
    base["seller"]["endpoint"]["scheme"] = "EM"
    assert "PEPPOL-EN16931-CL008" in ids(run(base)[0])


def test_endpoint_checksums(base):
    base["buyer"]["endpoint"] = {"scheme": "0088", "id": "5060012345674"}
    assert "PEPPOL-COMMON-R040" in ids(run(base)[0])
    base["buyer"]["endpoint"] = {"scheme": "0088", "id": "5060012345679"}
    assert "PEPPOL-COMMON-R040" not in ids(run(base)[0])
    base["buyer"]["endpoint"] = {"scheme": "0208", "id": "0403019262"}
    assert "PEPPOL-COMMON-R043" in ids(run(base)[0])


def test_dutch_formats_are_warnings_not_errors(base):
    base["buyer"]["endpoint"] = {"scheme": "0106", "id": "123"}
    errs, warns = run(base)
    assert "PEPPOL-COMMON-R054" not in ids(errs) and "PEPPOL-COMMON-R054" in ids(warns)


def test_reference_required(base):
    base.pop("buyer_reference")
    assert "PEPPOL-EN16931-R003" in ids(run(base)[0])
    base["order_reference"] = "PO"
    assert "PEPPOL-EN16931-R003" not in ids(run(base)[0])


@pytest.fixture
def de(base):
    base["seller"]["address"]["country"] = "DE"
    base["buyer"]["address"]["country"] = "DE"
    base["seller"]["vat_id"] = "DE123456789"
    base["buyer"].pop("vat_id")
    for ln in base["lines"]:
        ln["vat_rate"] = "19"
    base.pop("allowances")
    return base


def test_domestic_german_rules_fire(de):
    de["seller"].pop("contact")
    de.pop("buyer_reference")
    de.pop("payment")
    got = ids(run(de)[0])
    assert {"DE-R-005", "DE-R-006", "DE-R-007", "DE-R-015", "DE-R-001"} <= got


def test_domestic_german_complete_passes(de):
    de["seller"]["contact"] = {"name": "A", "phone": "030 123456", "email": "a@b.example"}
    errs, warns = run(de)
    assert errs == [] and warns == []


def test_german_rules_do_not_apply_cross_border(base):
    base["seller"]["address"]["country"] = "DE"
    base["seller"]["vat_id"] = "DE123456789"
    base["seller"].pop("contact")
    assert not [m for m in run(base)[0] if m.startswith("DE-R")]


def test_german_email_phone_iban_are_warnings(de):
    de["seller"]["contact"] = {"name": "A", "phone": "12", "email": "a@@b"}
    de["payment"]["iban"] = "DE89370400440532013001"
    errs, warns = run(de)
    assert {"DE-R-019", "DE-R-027", "DE-R-028"} <= ids(warns)
    assert not ({"DE-R-019", "DE-R-027", "DE-R-028"} & ids(errs))


def test_german_category_o_needs_a_rate(de):
    de["seller"].pop("vat_id")
    de["seller"]["legal_id"] = "HRB 1"
    de["lines"] = [{"description": "x", "quantity": "1", "unit_price": "1", "vat_category": "O", "exemption_reason": "r"}]
    assert "DE-R-014" in ids(run(de)[0])


def test_missing_due_date_is_an_advisory(base):
    base.pop("due_date")
    errs, warns = run(base)
    assert errs == [] and any(w.startswith("BR-CO-25") for w in warns)
    base["payment"]["terms"] = "30 days"
    assert run(base)[1] == []


def test_findings_is_errors_plus_warnings(base):
    base["buyer"]["endpoint"] = {"scheme": "0106", "id": "1"}
    inv = build_invoice(base)
    t = compute(inv)
    assert len(findings(inv, t)) == len(preflight(inv, t)) + len([m for m in advisories(inv, t) if not m.startswith("BR-CO-25")])
