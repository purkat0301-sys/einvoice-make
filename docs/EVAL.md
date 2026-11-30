# What was measured

Run on 2026-11-29 (Asia/Shanghai). The question is simple: **when this tool says a document is fine, do independent validators agree, and when the validators would reject it, did the tool already refuse?** Nothing here is labelled by me except where a line says "own".

## The three oracles (all external to this project)

| Oracle | What it is | How it is run |
|---|---|---|
| UBL 2.1 XSD | the OASIS schemas for `Invoice` and `CreditNote` | `xmlschema` |
| EN 16931 | the compiled Schematron of [ConnectingEurope/eInvoicing-EN16931](https://github.com/ConnectingEurope/eInvoicing-EN16931) (EUPL-1.2), `EN16931-UBL-validation.xslt` | Saxon (`saxonche`) |
| Peppol BIS 3 | `PEPPOL-EN16931-UBL.sch` from OpenPEPPOL/peppol-bis-invoice-3 (the repository has no licence file, so it is read and run locally only and nothing from it is copied here; only counts and rule ids are quoted) | `eval/oracles.py`, which translates the Schematron into an XSLT 2.0 stylesheet |

The Peppol rules are published as a Schematron source, not as a compiled stylesheet, so I wrote a 60-line translator (`schematron_to_xslt` in `eval/oracles.py`) and checked **the translator** before trusting its verdicts:

- `eval/check_runner.py`: the official EN 16931 Schematron source, translated by my code, gives **the same failed-assertion ids as the official compiled stylesheet on 1804 of 1804 documents** (457 real example files plus three mutated copies of each; 139 different rules fail somewhere in the set).
- `eval/check_peppol_runner.py`: OpenPEPPOL's own unit tests (the UBL test sets, which label each small document with the rule that must fire or must not fire; labels by the rule authors) give **613 agreeing, 0 disagreeing**, with 65 labels outside the rules in the Peppol file (EN 16931 core ids) not counted.

Neither check proves the translator is perfect (Schematron features that neither rule file uses are not supported), but both rule files run through it behave as their authors' own tests expect.

## 1. Documents the tool builds are accepted

`eval/run_eval.py` generates random invoices from a seed (`eval/gen.py`): invoices and credit notes, 1 to 8 lines, fractional quantities, unit prices with up to 4 decimals, VAT categories S, Z, E, AE, K, G and O in mixes, 0 to 2 document allowances and charges, prepayments, both profiles, a spread of countries including complete domestic German invoices, and six currencies. Each is built and sent to all three oracles (fatal findings; warnings are listed separately in the tool).

```
python eval/run_eval.py -n 3000 --start 10000
{'built': 2995, 'valid': 2995, 'rejected by pre-checks': 5}
```

**2995 of 2995 built documents pass XSD, EN 16931 and Peppol.** The other 5 of 3000 inputs were refused by the tool's own rule pre-checks (incomplete domestic German data produced by the generator), so they never reached a validator.

This is not a first-try result. The first run, with the tool as first written and no pre-checks, built 253 documents of which only 51 were valid, and the validators showed what I had missed:

- my bugs: a `Percent` element on category O lines (BR-O-05 to 07), a payment-means code that demands an account (BR-61) on credit notes with a due date, and a generator bug that produced category "A";
- rules the tool did not know: identifier check digits on Peppol endpoints (GLN, Belgian enterprise number, Swedish organisation number: PEPPOL-COMMON-R040, R043, R049), seller identification (BR-CO-26), VAT identifiers needed for AE and K (BR-AE-02 to 04) and the German domestic rules (DE-R-*).

The mutation runs of section 2 found two more of my bugs later: one VAT breakdown per category and exemption reason instead of one per category (BR-O-01, BR-E-01), and a delivery address without city and postcode on domestic German invoices (DE-R-010, DE-R-011). All of these are now built in or pre-checked, and the 3000-document run above is clean. A run on 1000 other seeds (2000 to 2999) during development was also clean (994 built, 994 valid, 6 refused by the pre-checks).

## 2. What the tool refuses, validators refuse too

`python eval/run_eval.py -n 1500 --mutate` takes generated invoices, breaks 1 to 3 things at random from 17 mutations (own list: drop a VAT id, break a check digit, wrong endpoint scheme, drop the buyer reference, make both parties German and drop the contact, mix category O with others, drop delivery details, two exemption reasons in one category, and so on), builds the document **without** the tool's pre-checks, and compares:

```
 1500  documents
 1176  both reject
 1176    of which a named rule was also fired by a validator
  260  both accept
   64  pre-checks reject by design (conflicting exemption reasons; the merged XML is valid)
```

- 0 documents rejected by a validator that the pre-checks accepted, and 0 rejected by the pre-checks that the validators accepted, apart from the 64 by-design cases: two different exemption reasons in one category cannot be shown on the single breakdown the standard allows, so the tool refuses instead of silently dropping one reason (the XML it would have built is valid).
- In all 1176 documents both sides reject, the rule id the tool names was also fired by a validator.
- **The mutation list is in-sample.** Several mutations exist because an earlier run showed a miss (delivery address in domestic German invoices, category O with a missing rate, one breakdown per category). A rule I never thought of would not be found by this test. The first mutation run had 2 misses and further ones appeared after I added the delivery and category cases; all were fixed.

## 3. The identifier checks, differentially

`python eval/diff_ids.py` puts random identifiers into an otherwise valid document and compares the tool's verdict with the validator's:

- endpoint identifiers for 8 schemes (0088 GLN, 0208, 0007, 0192, 0106, 0190, 0217, 9944), 60 random values each (100 for 0192), about half built to be valid;
- all 675 two-letter VAT prefixes other than EL (BR-CO-09);
- 80 random IBANs, half with one digit changed (DE-R-019);
- 7 telephone and 12 e-mail strings (DE-R-027, DE-R-028).

**1294 of 1294 verdicts agree.** An earlier run disagreed on 4 e-mail strings because I had implemented the rule's prose ("two characters on each side") while the validator implements its regular expression; the tool now follows the validator.

## 4. The built-in broken example

`examples/broken.json` has five deliberate problems. The tool refuses it with five messages. Built with `--no-rule-checks` and sent to the validators, they report BR-CO-09, BR-AE-02, PEPPOL-EN16931-CL008, PEPPOL-COMMON-R040 and PEPPOL-EN16931-R003: the same five rules.

## 5. Version 0.2.0: line allowances and charges, Dutch rules (run 2026-11-30)

The generator (`eval/gen.py`) now also puts 1 or 2 allowances or charges on about a third of the lines (half as a percentage, half as an amount; with a reason, a code from UNCL 5189 / 7161, or both), adds an `invoice_reference` to some documents, and turns about one in nine of the domestic-style scenarios into a complete Dutch-supplier invoice (KvK legal id or none, a Dutch buyer in 6 of 10, SEPA transfer, code 30 or 57, an invoice reference on credit notes). These additions draw from a separate random stream, so the 0.1.0 parts of each seed are unchanged. The rule files and the oracles are the same as in sections 1 to 4.

Seeds 500 to 1499 were used during development. The numbers below are from seeds 30000 to 32999, run once after the code was final.

```
python eval/run_eval.py -n 3000 --start 30000
{'built': 2991, 'valid': 2991, 'rejected by pre-checks': 9}
```

Those 3000 inputs contain 2350 documents with line allowances or charges (7332 in total, 3691 of them percentages), 176 Dutch-supplier documents (95 with a Dutch buyer, 26 credit notes) and 314 with an invoice reference. The 9 refusals are the generator's incomplete German data, as in section 1.

`--mutate --nl` adds 8 mutations to the 17 of section 2: six Dutch ones (drop the seller street; legal id without KvK/OIN scheme; Dutch buyer with no street or postcode; payment means code 1 between Dutch parties; no payment means at all; credit note without invoice reference) and two that apply anywhere (code 30 without IBAN; direct-debit code 49).

```
python eval/run_eval.py -n 1500 --start 30000 --mutate --nl
 1493  documents
 1298  both reject
 1298    of which a named rule was also fired by a validator
  158  both accept
   37  pre-checks reject by design (conflicting exemption reasons; the merged XML is valid)
    7  input rejected before rules (skipped)
```

0 misses and 0 false refusals. What the development runs found:

- **Two real gaps, not Dutch-specific.** The first development run had 5 of 399 documents rejected: payment means code 30 without an IBAN (BR-61) and direct-debit codes 49 and 59 without a mandate reference (PEPPOL-EN16931-R061). Both could already happen in 0.1.0 if a user set `payment.means_code`. Both are now pre-checks; the generator was changed to valid Dutch codes.
- **Sensitivity.** With the sign of line allowances flipped on purpose (added instead of subtracted), 209 of 298 built documents were rejected, all by PEPPOL-EN16931-R120. The EN 16931 stylesheet does not check the line net amount, so for plain `en16931` documents only the tool's own arithmetic and the unit tests guard it. The change was reverted.
- The identifier check of section 3 was re-run unchanged: 1294 of 1294 agree.

As in section 2, the mutation list is my own and in-sample. NL-R-006 (tax representative) and NL-R-009 (order line reference) cannot be triggered because the tool writes neither element.

## What is not covered (limits)

- **Not a complete validator.** Only the rules that a generator can break are pre-checked. The XSD, EN 16931 and Peppol oracles are the real check; run one on anything you send to a customer. The commands in `eval/` need the rule files, which live outside this repository.
- **Peppol and EN 16931 core only.** The XRechnung CIUS (BR-DE-*), Italian, Danish, Norwegian and Swedish national rules are not modelled. The German rules that Peppol applies to domestic invoices are, and since 0.2.0 the Dutch NL-R rules (section 5).
- **Two-decimal currencies.** All amounts use 2 decimals (half-up). Currencies without minor units are untested.
- **VAT categories S, Z, E, AE, K, G, O.** Not L or M (Canary Islands, Ceuta and Melilla), and no price-level discounts, no price base quantity, no attachments, no invoice period, no tax representative, no direct-debit mandate, no VAT accounting currency. Line-level allowances and charges and the preceding invoice reference were added in 0.2.0. Allowance and charge reason codes are not checked against UNCL 5189 / 7161; the generator only uses a few valid ones.
- **EL (Greek VAT prefix)** is accepted by the tool and by the Peppol copy of BR-CO-09, but the snapshot of the official EN 16931 stylesheet used here rejects it, so the generator never produces Greek invoices.
- **BR-CO-25** (due date or payment terms needed when an amount is due) is in the standard's text but not in the UBL Schematron we ran, so the tool prints it as a warning and does not refuse.
- The generator draws from a small set of countries (FR, ES, AT, BE, PL, IE, FI, PT, CZ, DE, LU, HU for parties; US, GB, CH for buyers outside the EU). It tests rule logic, not every country's identifier format.
- Identifier checks cover the Peppol rules for the 8 schemes above (the only rules the Peppol file has for them); other schemes are only checked for being four digits. The full list of valid scheme codes is not embedded.

## Reproduce

```bash
python -m venv evalvenv && evalvenv/bin/pip install saxonche xmlschema
# the three rule/schema sources, outside this repository:
#   git clone https://github.com/ConnectingEurope/eInvoicing-EN16931   (EUPL-1.2)
#   git clone https://github.com/OpenPEPPOL/peppol-bis-invoice-3       (read-only use, see above)
#   https://docs.oasis-open.org/ubl/os-UBL-2.1/UBL-2.1.zip
export EINVOICE_CORPUS=/path/to/the/folder/holding/them   # layout: see eval/oracles.py
evalvenv/bin/python eval/run_eval.py -n 3000 --start 10000
```

The raw output of the runs quoted above is in [eval-output.txt](eval-output.txt).
