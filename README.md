> **Need to send an e-invoice and don't want to hand-write 150 lines of UBL XML?**
> einvoice-make turns one small JSON file (and optionally a CSV of line items) into an EN 16931 / Peppol BIS Billing 3 UBL invoice or credit note, works out every total and VAT amount in `Decimal`, and refuses to write a file the validators would reject. Zero dependencies.

<div align="center">

# einvoice-make

**JSON and CSV in, validator-clean UBL 2.1 e-invoice out.**

[![CI](https://github.com/purkat0301-sys/einvoice-make/actions/workflows/ci.yml/badge.svg)](https://github.com/purkat0301-sys/einvoice-make/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB.svg)](pyproject.toml)
[![Dependencies: 0](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](pyproject.toml)

<img src="docs/refused.svg" alt="einvoice-make refusing a broken invoice and naming five violated rules" width="900">

<sub>Real output on <a href="examples/broken.json">examples/broken.json</a>, made with <a href="https://github.com/purkat0301-sys/readme-shots">readme-shots</a>.</sub>

</div>

---

## Why

Since 2025 Germany requires structured e-invoices between businesses, and France, Poland, Belgium and others are following. The usual route is an ERP module or a paid service. If you only need to send a few invoices, or generate them from a spreadsheet export, you need something small that outputs the format correctly. The format is unforgiving: a wrong rounding, a missing seller contact for a German customer, or an endpoint id with a bad check digit gets the invoice bounced by the customer's system days later. This tool computes the arithmetic, checks the rules that a generator can break, and tells you in plain words what to fix before anything is written.

## Quick start

```bash
pip install git+https://github.com/purkat0301-sys/einvoice-make

einvoice-make example > invoice.json                 # a complete, valid starting point
einvoice-make build invoice.json -o invoice.xml --summary
einvoice-make build header.json --lines lines.csv -o invoice.xml   # lines from a spreadsheet export
```

The input is one JSON file: number, dates, currency, seller, buyer, payment, optional document allowances and charges, and lines (each line can carry its own discounts and charges). Examples for a cross-border sale, a domestic German invoice, a Dutch invoice with line discounts, a reverse-charge supply, a credit note and a CSV of lines are in [examples/](examples); each has the XML it produces next to it.

<div align="center">
<img src="docs/totals.svg" alt="the VAT breakdown and monetary totals of the generated German invoice" width="900">
</div>

The totals above are what the tool computed for [examples/domestic-de.json](examples/domestic-de.json): a 19% and a 7% breakdown, an express-delivery charge, and 3299.66 EUR payable.

## What it does

- **Invoices and credit notes** (UBL 2.1 `Invoice` type 380, `CreditNote` type 381) with the Peppol BIS Billing 3.0 identifiers, or plain EN 16931 with `"profile": "en16931"`.
- **VAT categories** S (standard), Z (zero), E (exempt), AE (reverse charge), K (intra-community), G (export) and O (not subject to VAT), with the exemption text where the standard wants it.
- **Line discounts and charges**: `"allowances": [{"percent": "10", "reason": "Volume discount"}]` or `{"amount": "6.00", ...}` on any line, or `allowance`, `allowance_percent`, `allowance_reason`, `charge`, ... columns in the CSV. Percentages are written with their base amount, as Peppol requires.
- **Arithmetic in `Decimal`**: line amounts, per-breakdown VAT, line and document allowances and charges, prepayments, payable amount. The rounding policy (half-up, line by line, VAT per breakdown) is stated in `calc.py`.
- **Rule pre-checks** that name the rule they come from: VAT-id country prefix, seller identification, reverse-charge and intra-community needs, the Peppol endpoint and reference requirements, the check digits Peppol validates on endpoint ids (GLN, Belgian, Swedish, Norwegian numbers and a few format rules), the German domestic rules that apply when seller and buyer are both in Germany (seller contact, buyer reference, city and post code, payment instructions, IBAN), and the Dutch rules for sellers in the Netherlands (full addresses, KvK or OIN legal id, payment means, invoice reference on credit notes).
- **All problems at once**: bad input gives a list, and nothing is written. `--no-rule-checks` writes the file anyway, which is how the checks were tested.
- Warnings (the Peppol rules flagged "warning", and BR-CO-25) are printed to stderr and do not stop the build.

## What was measured

[docs/EVAL.md](docs/EVAL.md) has the method, the numbers and the misses. The oracles are the OASIS UBL 2.1 XSD, the official compiled EN 16931 Schematron, and the Peppol BIS 3 Schematron (run through a small translator that was itself checked against the official stylesheet on 1804 of 1804 documents and against OpenPEPPOL's own unit tests, 613 agreeing and 0 disagreeing).

<div align="center">
<img src="docs/validators.svg" alt="the six example invoices passing the XSD, EN 16931 and Peppol validators" width="760">
</div>

- **2995 of 2995** randomly generated invoices and credit notes (all categories, allowances, charges, prepayments, domestic German cases) pass all three validators. The first run of the same experiment, before the fixes, gave 51 valid of 253: the validators found my bugs and the rules I had not known about, and EVAL.md lists them. That is not a first-try score.
- Breaking 1500 generated invoices at random in 17 ways (the list is mine, and partly written after earlier misses, so it is in-sample): wherever a validator rejects the result, the pre-checks already refused it, with the same rule id named, in all 1176 cases; 64 more were refused by design (two exemption reasons in one category).
- 1294 of 1294 identifier verdicts (check digits, VAT prefixes, IBANs, e-mail and phone strings) agree with the validators.
- **0.2.0, new seeds**: 2991 of 2991 built documents pass all three validators, with 7332 line allowances and charges (half of them percentages) and 176 Dutch-supplier invoices in the set. With 8 new mutations added (six Dutch, two payment means), 1298 of 1298 documents that a validator rejects were already refused with the same rule named, and 0 were refused that the validators accept, apart from 37 by design.
- 108 unit tests on Python 3.10 to 3.13. The validator-based eval is not run in CI because it needs rule files kept outside this repository.

## Limits

- **It is not a validator.** Only rules a generator can break are pre-checked. Before you rely on it for a new customer, run the file through the customer's validator or a Peppol access point.
- **Peppol BIS 3 and plain EN 16931 only.** No XRechnung CIUS (BR-DE-*), and no Italian, Danish, Norwegian or Swedish national rules. The Dutch NL-R rules are pre-checked except NL-R-006 (tax representatives are not supported) and NL-R-009 (order line references are not written).
- Two-decimal currencies only. VAT categories L and M, price-level discounts (gross price), price base quantity, attachments, invoice periods, direct-debit mandates and tax representatives are not supported. Allowance and charge reason codes are written as given and not checked against their code lists.
- It writes the XML. It does not sign it, send it over the Peppol network, or embed it in a PDF (Factur-X / ZUGFeRD).
- Rule coverage was checked against the rule files as they were on 2026-11-29 (re-used unchanged on 2026-11-30). Later versions of the rules can differ.

## Compared with other options

- Hosted services and ERP modules cover more syntaxes and delivery; they are not free or not local. Not run here.
- A GitHub search on 2026-11-29 found Python libraries for building e-invoice XML, mostly for the CII syntax (Factur-X / ZUGFeRD); I did not run any of them and make no claim about them.

## Develop

```bash
python -m pip install -r requirements-dev.txt -e .
python -m pytest
```

Dependencies are pinned in `requirements-dev.txt`, and the workflow actions are pinned to commit SHAs. Plan: [ROADMAP.md](ROADMAP.md). Changes: [CHANGELOG.md](CHANGELOG.md).

## License

MIT, see [LICENSE](LICENSE). The example invoices were written for this repository; every name, number and identifier in them is made up.
