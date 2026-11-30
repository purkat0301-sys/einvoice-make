"""All money arithmetic, in Decimal, rounded half-up to 2 places.

Rounding policy (stated because EN 16931 leaves it open): each line net amount
is rounded to cents; each VAT breakdown's tax is the rounded sum of the taxable
base times the rate; totals add the rounded parts.  That is what the standard's
cross-check rules (BR-CO-10 to BR-CO-16) require to hold exactly.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from .model import Invoice

CENT = Decimal("0.01")


def money(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class Breakdown:
    category: str
    rate: Decimal
    reason: str
    reason_code: str
    taxable: Decimal
    tax: Decimal


@dataclass
class Totals:
    line_nets: list[Decimal]
    sum_lines: Decimal
    allowances: Decimal
    charges: Decimal
    net: Decimal
    breakdowns: list[Breakdown]
    tax: Decimal
    gross: Decimal
    prepaid: Decimal
    payable: Decimal


def compute(inv: Invoice) -> Totals:
    # line net = quantity x price, rounded, minus line allowances plus line charges (EN 16931 BT-131; PEPPOL-EN16931-R120)
    nets = [money(ln.quantity * ln.unit_price) + sum((a.amount if a.is_charge else -a.amount for a in ln.adjustments), Decimal(0))
            for ln in inv.lines]
    groups: dict[tuple[str, Decimal, str, str], Decimal] = {}
    first_reason: dict[str, tuple[str, str]] = {}

    def add(cat: str, rate: Decimal, reason: str, code: str, amt: Decimal) -> None:
        if cat != "S":  # E, AE, K, G, O: exactly one breakdown per category (BR-E-01 ...); the first reason is used
            reason, code = first_reason.setdefault(cat, (reason, code))
        k = (cat, rate, reason, code)
        groups[k] = groups.get(k, Decimal(0)) + amt

    for ln, n in zip(inv.lines, nets):
        add(ln.category, ln.rate, ln.reason, ln.reason_code, n)
    allow = Decimal(0)
    charge = Decimal(0)
    for a in inv.adjustments:
        amt = money(a.amount)
        if a.is_charge:
            charge += amt
            add(a.category, a.rate, a.exemption_reason, "", amt)
        else:
            allow += amt
            add(a.category, a.rate, a.exemption_reason, "", -amt)

    bds = []
    for (cat, rate, reason, code), base in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2], kv[0][3])):
        base = money(base)
        bds.append(Breakdown(cat, rate, reason, code, base, money(base * rate / 100)))

    sum_lines = sum(nets, Decimal(0))
    net = sum_lines - allow + charge
    tax = sum((b.tax for b in bds), Decimal(0))
    gross = net + tax
    prepaid = money(inv.prepaid)
    return Totals(nets, sum_lines, allow, charge, net, bds, tax, gross, prepaid, gross - prepaid)
