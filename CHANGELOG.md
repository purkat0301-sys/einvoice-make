# Changelog

Dates are Asia/Shanghai.

## [0.1.0] - 2026-11-29
- Build UBL 2.1 invoices (380) and credit notes (381) for Peppol BIS Billing 3.0 or plain EN 16931 from a JSON file and an optional lines CSV.
- VAT categories S, Z, E, AE, K, G, O; document allowances, charges and prepayments; all arithmetic in Decimal.
- Rule pre-checks named after the EN 16931, Peppol and German domestic rules; warnings kept separate from refusals.
- Measured against the UBL XSD, the official EN 16931 Schematron and the Peppol Schematron (docs/EVAL.md).
