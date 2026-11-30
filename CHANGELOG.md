# Changelog

Dates are Asia/Shanghai.

## [0.2.0] - 2026-11-30
- Line-level allowances and charges (BG-27, BG-28): `allowances` / `charges` lists on a JSON line, as an `amount` or a `percent` of quantity x price (written with base amount and percentage), or `allowance*` / `charge*` columns in the lines CSV. The line net amount and the VAT breakdowns include them.
- Dutch supplier rules (Peppol NL-R-001 to NL-R-005, NL-R-007, NL-R-008) are pre-checked: full addresses, KvK/OIN legal-id scheme, payment means, and an invoice reference on credit notes.
- New fields: `invoice_reference` and `invoice_reference_date` (preceding invoice, BG-3) and `legal_id_scheme` on parties.
- New pre-checks for every country: BR-61 (credit transfer codes 30 and 58 need an IBAN) and PEPPOL-EN16931-R061 (direct-debit codes 49 and 59 need a mandate, which the tool does not write).
- New example `examples/invoice-nl.json` (Dutch seller and buyer, a percentage discount, a fixed charge and a fixed allowance).
- Eval re-run on new seeds with line allowances, charges and Dutch invoices in the generator, and 8 more mutations (docs/EVAL.md, section 5).

## [0.1.0] - 2026-11-29
- Build UBL 2.1 invoices (380) and credit notes (381) for Peppol BIS Billing 3.0 or plain EN 16931 from a JSON file and an optional lines CSV.
- VAT categories S, Z, E, AE, K, G, O; document allowances, charges and prepayments; all arithmetic in Decimal.
- Rule pre-checks named after the EN 16931, Peppol and German domestic rules; warnings kept separate from refusals.
- Measured against the UBL XSD, the official EN 16931 Schematron and the Peppol Schematron (docs/EVAL.md).
