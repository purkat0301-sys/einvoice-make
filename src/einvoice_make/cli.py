"""Command line: ``einvoice-make build`` and ``einvoice-make example``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .calc import compute
from .model import InvoiceError, build_invoice, parse_lines_csv
from .rules import advisories, preflight
from .ubl import to_xml

EXAMPLE = {
    "type": "invoice",
    "number": "INV-2026-0042",
    "issue_date": "2026-11-29",
    "due_date": "2026-12-29",
    "currency": "EUR",
    "buyer_reference": "PO-7781",
    "seller": {
        "name": "Nordlicht Werkzeuge GmbH",
        "vat_id": "DE123456789",
        "endpoint": {"scheme": "9930", "id": "DE123456789"},
        "address": {"street": "Hafenstrasse 12", "city": "Hamburg", "postcode": "20457", "country": "DE"},
        "contact": {"name": "Anna Becker", "email": "billing@nordlicht.example"},
    },
    "buyer": {
        "name": "Atelier Lumiere SARL",
        "vat_id": "FR12345678901",
        "endpoint": {"scheme": "9957", "id": "FR12345678901"},
        "address": {"street": "4 rue des Fleurs", "city": "Lyon", "postcode": "69002", "country": "FR"},
    },
    "payment": {"iban": "DE89370400440532013000", "reference": "INV-2026-0042"},
    "allowances": [{"amount": "10.00", "reason": "Loyalty discount", "vat_category": "S", "vat_rate": "19"}],
    "lines": [
        {"description": "Cordless drill 18V", "quantity": "3", "unit": "C62", "unit_price": "89.90", "vat_category": "S", "vat_rate": "19"},
        {"description": "Safety goggles", "quantity": "10", "unit": "C62", "unit_price": "4.25", "vat_category": "S", "vat_rate": "19"},
    ],
}


def _read_json(path: str):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise InvoiceError([f"{path}: {exc.strerror or exc}"]) from None
    except json.JSONDecodeError as exc:
        raise InvoiceError([f"{path}: not valid JSON ({exc})"]) from None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="einvoice-make", description="Build EN 16931 / Peppol BIS 3 UBL invoices from JSON (+ a lines CSV).")
    ap.add_argument("--version", action="version", version=f"einvoice-make {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="write the UBL XML for one invoice")
    b.add_argument("invoice", help="invoice JSON file")
    b.add_argument("--lines", help="CSV of line items (replaces any lines in the JSON)")
    b.add_argument("-o", "--out", help="output file (default: print to stdout)")
    b.add_argument("--no-rule-checks", action="store_true", help="skip the built-in rule pre-checks (used to test them against a validator)")
    b.add_argument("--summary", action="store_true", help="print the totals to stderr")
    sub.add_parser("example", help="print a complete example invoice JSON")
    args = ap.parse_args(argv)

    if args.cmd == "example":
        print(json.dumps(EXAMPLE, indent=2))
        return 0
    try:
        data = _read_json(args.invoice)
        rows = None
        if args.lines:
            try:
                rows = parse_lines_csv(Path(args.lines).read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError) as exc:
                raise InvoiceError([f"{args.lines}: {getattr(exc, 'strerror', None) or exc}"]) from None
        inv = build_invoice(data, rows)
        totals = compute(inv)
        if not args.no_rule_checks:
            problems = preflight(inv, totals)
            if problems:
                raise InvoiceError(problems)
    except InvoiceError as exc:
        print(f"einvoice-make: {len(exc.problems)} problem(s), nothing written:", file=sys.stderr)
        for p in exc.problems:
            print(f"  - {p}", file=sys.stderr)
        return 1
    xml = to_xml(inv, totals)
    for w in advisories(inv, totals):
        print(f"warning: {w}", file=sys.stderr)
    if args.summary:
        print(
            f"{inv.kind} {inv.number}: net {totals.net} + VAT {totals.tax} = {totals.gross}"
            + (f", prepaid {totals.prepaid}" if totals.prepaid else "") + f", payable {totals.payable} {inv.currency}",
            file=sys.stderr,
        )
    if args.out:
        Path(args.out).write_text(xml, encoding="utf-8")
        print(f"wrote {args.out}", file=sys.stderr)
    else:
        sys.stdout.write(xml)
    return 0
