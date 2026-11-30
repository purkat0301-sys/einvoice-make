"""Generate N random invoices, build them, and ask the external validators.

modes:
  valid   (default)  every document the tool *accepts* must pass XSD + EN16931 + Peppol.
  mutate             break accepted documents (own mutation list, see MUTATIONS); every
                     document a validator rejects must also be rejected by the tool's
                     pre-checks (``rule_checks`` off vs on).
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from einvoice_make.calc import compute  # noqa: E402
from einvoice_make.model import InvoiceError, build_invoice  # noqa: E402
from einvoice_make.rules import preflight  # noqa: E402
from einvoice_make.ubl import to_xml  # noqa: E402
from gen import make  # noqa: E402
from oracles import Oracles  # noqa: E402


def build(d: dict, checks: bool):
    inv = build_invoice(copy.deepcopy(d))
    t = compute(inv)
    problems = preflight(inv, t) if checks else []
    return inv, t, problems


def verdict(o: Oracles, path: str) -> dict[str, list[str]]:
    """Fatal findings only: warnings never make a validator reject a document."""
    return {"xsd": o.xsd(path), "en16931": sorted(set(o.en16931(path, warnings=False))), "peppol": sorted(set(o.peppol(path, warnings=False)))}


def _first(d, *path):
    for k in path[:-1]:
        d = d.setdefault(k, {})
    return d


def _m_drop_seller_vat(d):
    d["seller"].pop("vat_id", None)


def _m_drop_buyer_vat(d):
    d["buyer"].pop("vat_id", None)


def _m_bad_prefix(d):
    if d["seller"].get("vat_id"):
        d["seller"]["vat_id"] = "ZZ" + d["seller"]["vat_id"][2:]


def _m_drop_endpoint(d):
    d["seller" if len(d["number"]) % 2 else "buyer"].pop("endpoint", None)


def _m_break_checksum(d):
    for who in ("seller", "buyer"):
        ep = d[who].get("endpoint")
        if ep and ep["scheme"] in ("0088", "0208", "0007") and "bad" not in ep:
            last = int(ep["id"][-1])
            ep["id"] = ep["id"][:-1] + str((last + 3) % 10)
            return


def _m_scheme_em(d):
    d["buyer"].setdefault("endpoint", {"id": "x"})["scheme"] = "EM"


def _m_drop_refs(d):
    d.pop("buyer_reference", None)
    d.pop("order_reference", None)


def _m_drop_due(d):
    d.pop("due_date", None)
    d.get("payment", {}).pop("terms", None)


def _m_domestic_de(d):
    for who in ("seller", "buyer"):
        d[who]["address"]["country"] = "DE"
    d["seller"].pop("contact", None)
    d["buyer"]["address"].pop("city", None)


def _m_domestic_de_ok_but_no_ref(d):
    for who in ("seller", "buyer"):
        d[who]["address"]["country"] = "DE"
    d["seller"]["contact"] = {"name": "A B", "phone": "+49 30 1234567", "email": "a@b.example"}
    d.pop("buyer_reference", None)
    d["order_reference"] = "PO-1"


def _m_domestic_bad_contact(d):
    for who in ("seller", "buyer"):
        d[who]["address"]["country"] = "DE"
    d["seller"]["contact"] = {"name": "A B", "phone": "12", "email": "a@@b"}
    d["buyer_reference"] = "x"
    d.setdefault("payment", {}).update({"iban": "DE89370400440532013001"})


def _m_add_o(d):
    d["lines"][0].update({"vat_category": "O", "vat_rate": "0", "exemption_reason": "Out of scope"})


def _m_drop_delivery(d):
    d.pop("delivery", None)


def _m_vat_on_o(d):
    d["seller"]["vat_id"] = "DE123456789"


def _m_drop_ids(d):
    d["seller"].pop("vat_id", None)
    d["seller"].pop("legal_id", None)


def _m_two_e_reasons(d):
    d["lines"][0].update({"vat_category": "E", "vat_rate": "0", "exemption_reason": "Reason one"})
    d["lines"][-1].update({"vat_category": "E", "vat_rate": "0", "exemption_reason": "Reason two"})


def _m_two_o_reasons(d):
    d["lines"][0].update({"vat_category": "O", "vat_rate": "0", "exemption_reason": "Reason one"})
    d["lines"][-1].update({"vat_category": "O", "vat_rate": "0", "exemption_reason": "Reason two"})


def _make_nl(d):
    d["seller"]["address"] = {"street": "Keizersgracht 1", "city": "Amsterdam", "postcode": "1015 CJ", "country": "NL"}
    if d["seller"].get("vat_id"):
        d["seller"]["vat_id"] = "NL123456789B01"


def _m_nl_no_street(d):
    _make_nl(d)
    d["seller"]["address"].pop("street")


def _m_nl_legal_scheme(d):
    _make_nl(d)
    d["seller"]["legal_id"] = "12345678"
    d["seller"].pop("legal_id_scheme", None)


def _m_nl_buyer(d):
    _make_nl(d)
    d["buyer"]["address"] = {"city": "Rotterdam", "country": "NL"}
    d["buyer"]["legal_id"] = "87654321"


def _m_nl_means(d):
    _make_nl(d)
    d["buyer"]["address"] = {"street": "Coolsingel 40", "city": "Rotterdam", "postcode": "3011 AD", "country": "NL"}
    d.setdefault("payment", {})["means_code"] = "1"


def _m_nl_no_payment(d):
    _make_nl(d)
    d.pop("payment", None)
    d["payment"] = {"terms": "Net 30"}


def _m_nl_credit_no_ref(d):
    _make_nl(d)
    d["type"] = "credit_note"
    d.pop("invoice_reference", None)


MUTATIONS = [_m_two_e_reasons, _m_two_o_reasons, _m_drop_seller_vat, _m_drop_buyer_vat, _m_bad_prefix, _m_drop_endpoint, _m_break_checksum, _m_scheme_em, _m_drop_refs, _m_drop_due,
             _m_domestic_de, _m_domestic_de_ok_but_no_ref, _m_domestic_bad_contact, _m_add_o, _m_drop_delivery, _m_vat_on_o, _m_drop_ids]
def _m_transfer_no_account(d):
    pay = d.setdefault("payment", {})
    pay.pop("iban", None)
    pay["means_code"] = "30"


def _m_direct_debit(d):
    d.setdefault("payment", {})["means_code"] = "49"


NL_MUTATIONS = [_m_transfer_no_account, _m_direct_debit, _m_nl_no_street, _m_nl_legal_scheme, _m_nl_buyer, _m_nl_means, _m_nl_no_payment, _m_nl_credit_no_ref]  # 0.2.0


def mutate_main(a, o) -> int:
    """Break documents; compare 'validators reject' with 'pre-checks reject'."""
    import random

    tmp = Path(tempfile.mkdtemp())
    rng = random.Random(99)
    stat = Counter()
    miss: list[str] = []
    false_rej: list[str] = []
    for seed in range(a.start, a.start + a.n):
        d = make(seed)
        d["profile"] = "peppol"
        pool = MUTATIONS + NL_MUTATIONS if a.nl else MUTATIONS
        for m in rng.sample(pool, rng.choice([1, 1, 2, 3])):
            m(d)
        try:
            inv, t, _ = build(d, False)
        except InvoiceError:
            stat["input rejected before rules (skipped)"] += 1
            continue
        pre = preflight(inv, t)
        p = tmp / f"{seed}.xml"
        p.write_text(to_xml(inv, t), encoding="utf-8")
        v = verdict(o, str(p))
        fails = {r for k, x in v.items() for r in x}
        stat["documents"] += 1
        if fails and pre:
            stat["both reject"] += 1
            pre_ids = set(re.findall(r"[A-Z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+", " ".join(x.split(":")[0] for x in pre)))
            pre_rules = set()
            for x in pre:
                head = x.split(":")[0]
                pre_rules.update(re.findall(r"[A-Z][A-Za-z0-9]*(?:-[A-Z0-9a-z]+)+", head))
            # a pre-check rule id "BR-O-11..14" style means a family; match by prefix
            hit = any(any(f == r or f.startswith(r.split("..")[0][:-1]) for f in fails) for r in pre_rules)
            stat["  of which a named rule was also fired by a validator"] += hit
            if not hit:
                miss.append(f"(rule-id mismatch) seed {seed}: pre-checks {pre[:2]} validators {sorted(fails)[:4]}")
        elif fails and not pre:
            stat["validators reject, pre-checks accept (MISS)"] += 1
            miss.append(f"seed {seed}: {sorted(fails)[:5]}")
        elif pre and not fails and all("different exemption reasons" in x for x in pre):
            # by design: the tool merges the breakdown (validators accept the merged XML) but refuses to
            # silently drop one of two conflicting reasons
            stat["pre-checks reject by design (conflicting exemption reasons; the merged XML is valid)"] += 1
        elif pre and not fails:
            stat["pre-checks reject, validators accept (FALSE REJECT)"] += 1
            false_rej.append(f"seed {seed}: {pre[:2]}")
        else:
            stat["both accept"] += 1
    for k, n in stat.items():
        print(f"{n:5d}  {k}")
    for m in miss[:15]:
        print("MISS", m)
    for m in false_rej[:15]:
        print("FALSE", m)
    return 1 if miss or false_rej else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-n", type=int, default=400)
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--no-checks", action="store_true", help="skip pre-checks to see what the validators say")
    ap.add_argument("--show", type=int, default=5)
    ap.add_argument("--mutate", action="store_true")
    ap.add_argument("--nl", action="store_true", help="with --mutate: add the eight mutations of 0.2.0 (six Dutch NL-R, two payment means)")
    a = ap.parse_args()
    o = Oracles()
    if a.mutate:
        return mutate_main(a, o)
    tmp = Path(tempfile.mkdtemp())
    stats = Counter()
    seen: Counter = Counter()
    rej: Counter = Counter()
    shown = 0
    for seed in range(a.start, a.start + a.n):
        d = make(seed)
        try:
            inv, t, problems = build(d, not a.no_checks)
        except InvoiceError as exc:
            stats["input rejected (generator bug)"] += 1
            print("GEN-REJECT", seed, exc.problems[:2])
            continue
        if problems:
            stats["rejected by pre-checks"] += 1
            rej[problems[0].split(":")[0]] += 1
            continue
        p = tmp / f"{seed}.xml"
        p.write_text(to_xml(inv, t), encoding="utf-8")
        v = verdict(o, str(p))
        bad = {k: x for k, x in v.items() if x}
        stats["built"] += 1
        if bad:
            stats["INVALID per validators"] += 1
            for k, x in bad.items():
                for r in set(x):
                    seen[f"{k}:{r}"] += 1
            if shown < a.show:
                shown += 1
                print("INVALID seed", seed, d["lines"][0].get("vat_category"), {k: x[:4] for k, x in bad.items()})
        else:
            stats["valid"] += 1
    print(dict(stats))
    print("pre-check rejections by first rule:", dict(rej))
    for k, n in seen.most_common():
        print("  ", n, k)
    return 1 if stats["INVALID per validators"] or stats["input rejected (generator bug)"] else 0


if __name__ == "__main__":
    sys.exit(main())
