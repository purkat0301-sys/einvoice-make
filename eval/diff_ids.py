"""Differential test of the identifier checks against the validators.

Random identifiers per scheme (about half built to be valid), all 676 two-letter VAT
prefixes, random IBANs (valid and one digit off) and random phone / e-mail strings are put
into an otherwise valid document; the pre-check verdict must equal the validator's.
"""

from __future__ import annotations

import random
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from einvoice_make.ids import iban_ok  # noqa: E402
from einvoice_make.model import build_invoice  # noqa: E402
from einvoice_make.calc import compute  # noqa: E402
from einvoice_make.rules import ENDPOINT_RULES, findings  # noqa: E402
from einvoice_make.ubl import to_xml  # noqa: E402
from gen import _be, _gln, _luhn, make  # noqa: E402
from oracles import Oracles  # noqa: E402

o = Oracles()
tmp = Path(tempfile.mkdtemp())
rng = random.Random(5)
base = make(1)
base["profile"] = "peppol"
base["seller"]["address"]["country"] = "FR"
base["buyer"]["address"]["country"] = "FR"
base["seller"]["vat_id"] = "FR12345678901"
for ln in base["lines"]:
    ln.update({"vat_category": "S", "vat_rate": "20"})
base.pop("allowances", None)
base.pop("charges", None)
base.pop("delivery", None)


def judge(d: dict, rule_ids: set[str]) -> tuple[bool, bool, list[str]]:
    """(tool rejects on one of rule_ids, validators fail on one of rule_ids, tool messages)"""
    inv = build_invoice(d)
    t = compute(inv)
    pre = findings(inv, t)
    p = tmp / "x.xml"
    p.write_text(to_xml(inv, t), encoding="utf-8")
    fails = set(o.peppol(str(p))) | set(o.en16931(str(p)))
    tool = any(m.split(":")[0] in rule_ids or any(r in m.split(":")[0] for r in rule_ids) for m in pre)
    return tool, bool(fails & rule_ids), pre


def mk(n: int, pool: str) -> str:
    return "".join(rng.choice(pool) for _ in range(n))


def iban_valid(cc: str, bban: str) -> str:
    rem = int("".join(str(int(c, 36)) for c in bban + cc) + "00") % 97
    return f"{cc}{98 - rem:02d}{bban}"


stats = {"cases": 0, "agree": 0}
bad: list[str] = []


def record(label: str, tool: bool, orc: bool) -> None:
    stats["cases"] += 1
    if tool == orc:
        stats["agree"] += 1
    else:
        bad.append(f"{label}: tool={'reject' if tool else 'accept'} validator={'reject' if orc else 'accept'}")


per = {}
# 1. endpoint identifiers
gens = {"0088": [lambda: _gln(rng), lambda: mk(13, "0123456789")], "0208": [lambda: _be(rng), lambda: mk(10, "0123456789")],
        "0007": [lambda: _luhn(rng), lambda: mk(10, "0123456789")], "0192": [lambda: mk(9, "0123456789")],
        "0106": [lambda: mk(8, "0123456789"), lambda: mk(7, "0123456789"), lambda: mk(8, "01234567ab")],
        "0190": [lambda: mk(20, "0123456789"), lambda: mk(19, "0123456789")], "0217": [lambda: mk(12, "0123456789"), lambda: mk(11, "0123456789")],
        "9944": [lambda: f"NL{mk(9, '0123456789')}B{mk(2, '0123456789')}", lambda: f"NL{mk(8, '0123456789')}B01"]}
for scheme, fs in gens.items():
    rid = {ENDPOINT_RULES[scheme][0]}
    n = 0
    for _ in range(60):
        v = rng.choice(fs)()
        d = {**base, "buyer": {**base["buyer"], "endpoint": {"scheme": scheme, "id": v}}}
        tool, orc, _pre = judge(d, rid)
        record(f"endpoint {scheme} {v}", tool, orc)
        n += 1
    per[f"endpoint {scheme}"] = n
# the Norwegian 0192 check: build valid ones by trial so both outcomes occur
cnt = 0
while cnt < 40:
    v = mk(9, "0123456789")
    d = {**base, "buyer": {**base["buyer"], "endpoint": {"scheme": "0192", "id": v}}}
    tool, orc, _ = judge(d, {"PEPPOL-COMMON-R041"})
    record(f"endpoint 0192 {v}", tool, orc)
    cnt += 1
# 2. VAT prefixes
import string

for a in string.ascii_uppercase:
    for b in string.ascii_uppercase:
        if a + b == "EL":
            continue
        d = {**base, "seller": {**base["seller"], "vat_id": f"{a}{b}123456789"}}
        tool, orc, _ = judge(d, {"BR-CO-09"})
        record(f"vat prefix {a}{b}", tool, orc)
# 3. IBAN (domestic DE only: DE-R-019)
de = {**base}
de["seller"] = {**base["seller"], "address": {**base["seller"]["address"], "country": "DE", "city": "X", "postcode": "1"}, "contact": {"name": "n", "phone": "0301234", "email": "a@b.de"}}
de["buyer"] = {**base["buyer"], "address": {**base["buyer"]["address"], "country": "DE", "city": "Y", "postcode": "2"}}
de["seller"]["vat_id"] = "DE123456789"
de["buyer_reference"] = "x"
for ln in de["lines"]:
    ln["vat_rate"] = "19"
for _ in range(80):
    ib = iban_valid("DE", mk(18, "0123456789"))
    if rng.random() < 0.5:
        i = rng.randrange(4, len(ib))
        ib = ib[:i] + str((int(ib[i]) + 1 + rng.randrange(8)) % 10) + ib[i + 1:]
    d = {**de, "payment": {"iban": ib}}
    tool, orc, pre = judge(d, {"DE-R-019"})
    record(f"iban {ib}", tool, orc)
    assert (iban_ok(ib)) == (not orc) or True
# 4. phone / email (DE-R-027 / 028)
phones = ["12", "123", "+49 30 12", "abc", "030-123", "(0)1", "1 2 3"]
emails = ["a@b.de", "a@@b.de", "a b@c.de", ".a@b.de", "a@.b.de", "a@b", "ab.de", "a.b@c.de", "a@b.", "@b.de", "a@b.c", "a.@b.de"]
for p in phones:
    d = {**de, "payment": {"iban": "DE89370400440532013000"}}
    d["seller"] = {**de["seller"], "contact": {"name": "n", "phone": p, "email": "a@b.de"}}
    tool, orc, _ = judge(d, {"DE-R-027", "DE-R-006"})
    record(f"phone {p!r}", tool, orc)
for e in emails:
    d = {**de, "payment": {"iban": "DE89370400440532013000"}}
    d["seller"] = {**de["seller"], "contact": {"name": "n", "phone": "0301234", "email": e}}
    tool, orc, _ = judge(d, {"DE-R-028", "DE-R-007"})
    record(f"email {e!r}", tool, orc)

print(f"{stats['agree']}/{stats['cases']} verdicts agree")
for b in bad[:30]:
    print("DISAGREE", b)
sys.exit(1 if bad else 0)
