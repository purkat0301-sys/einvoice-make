from decimal import Decimal

from einvoice_make.calc import compute, money
from einvoice_make.model import build_invoice


def _inv(base, lines, **extra):
    base["lines"] = lines
    base.update(extra)
    base.pop("allowances", None)
    return build_invoice(base)


def line(q, p, cat="S", rate="19", **kw):
    return {"description": "x", "quantity": q, "unit_price": p, "vat_category": cat, "vat_rate": rate, **kw}


def test_money_rounds_half_up_not_bankers():
    assert money(Decimal("0.125")) == Decimal("0.13")
    assert money(Decimal("0.135")) == Decimal("0.14")
    assert money(Decimal("2.675")) == Decimal("2.68")


def test_line_net_is_rounded_per_line(base):
    inv = _inv(base, [line("3", "0.3333"), line("3", "0.3333")])
    t = compute(inv)
    assert t.line_nets == [Decimal("1.00"), Decimal("1.00")]
    assert t.sum_lines == Decimal("2.00")


def test_vat_is_computed_per_breakdown_not_per_line(base):
    # 0.4 net at 19% per line = 0.076 -> 0.08 each (0.16); per breakdown 0.8 * 19% = 0.152 -> 0.15
    inv = _inv(base, [line("1", "0.40"), line("1", "0.40")])
    t = compute(inv)
    assert len(t.breakdowns) == 1
    assert t.breakdowns[0].taxable == Decimal("0.80")
    assert t.breakdowns[0].tax == Decimal("0.15")
    assert t.gross == Decimal("0.95")


def test_groups_by_category_and_rate(base):
    inv = _inv(base, [line("1", "10", rate="19"), line("1", "10", rate="7"), line("1", "10", "Z", "0")])
    t = compute(inv)
    assert [(b.category, b.rate) for b in t.breakdowns] == [("S", Decimal("7")), ("S", Decimal("19")), ("Z", Decimal("0"))]
    assert t.tax == Decimal("0.70") + Decimal("1.90")


def test_allowance_and_charge_move_the_taxable_base(base):
    base["allowances"] = [{"amount": "5.00", "reason": "d", "vat_category": "S", "vat_rate": "19"}]
    base["charges"] = [{"amount": "2.00", "reason": "f", "vat_category": "S", "vat_rate": "19"}]
    base["lines"] = [line("1", "100.00")]
    t = compute(build_invoice(base))
    assert t.sum_lines == Decimal("100.00")
    assert t.allowances == Decimal("5.00") and t.charges == Decimal("2.00")
    assert t.net == Decimal("97.00")
    assert t.breakdowns[0].taxable == Decimal("97.00")
    assert t.tax == Decimal("18.43")  # 97 * 0.19 = 18.43
    assert t.gross == Decimal("115.43")


def test_prepaid_reduces_payable_only(base):
    inv = _inv(base, [line("1", "100")], prepaid="30")
    t = compute(inv)
    assert t.gross == Decimal("119.00")
    assert t.payable == Decimal("89.00")


def test_zero_rated_has_no_tax(base):
    inv = _inv(base, [line("2", "50", "Z", "0")])
    t = compute(inv)
    assert t.tax == Decimal("0.00") and t.gross == Decimal("100.00")


def test_exempt_reason_conflict_keeps_first_reason(base):
    inv = _inv(base, [line("1", "10", "E", "0", exemption_reason="A"), line("1", "10", "E", "0", exemption_reason="B")])
    t = compute(inv)
    assert len(t.breakdowns) == 1 and t.breakdowns[0].reason == "A"


def test_fractional_quantity(base):
    inv = _inv(base, [line("0.25", "1999.99")])
    assert compute(inv).line_nets == [Decimal("500.00")]  # 499.9975 -> 500.00


def test_negative_quantity_is_a_negative_line(base):
    inv = _inv(base, [line("5", "10"), line("-1", "10")])
    assert compute(inv).sum_lines == Decimal("40.00")
