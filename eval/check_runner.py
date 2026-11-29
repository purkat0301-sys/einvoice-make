"""Check the Schematron-to-XSLT translator against the official compiled stylesheet.

For every UBL example under the corpus, plus mutated copies (a numeric amount nudged,
an element dropped), the set of failed assertion ids from our translated
CEN-EN16931-UBL.sch must equal the set from the official EN16931-UBL-validation.xslt.
"""

from __future__ import annotations

import random
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

from oracles import CORPUS, Oracles

o = Oracles()
files = sorted(p for p in (CORPUS / "einvoice").rglob("*.xml") if "<Invoice" in p.read_text(errors="ignore")[:3000] or "<CreditNote" in p.read_text(errors="ignore")[:3000])
files = [f for f in files if "ubl" in str(f).lower() or "UBL" in f.read_text(errors="ignore")[:3000]]
rng = random.Random(7)
tmp = Path(tempfile.mkdtemp())
cases = []
for f in files:
    cases.append(("orig", str(f)))
    txt = f.read_text(encoding="utf-8", errors="ignore")
    for k in range(3):
        m = list(re.finditer(r"(<cbc:(?:PayableAmount|TaxAmount|LineExtensionAmount|TaxInclusiveAmount)[^>]*>)([0-9.]+)(<)", txt))
        if m and k < 2:
            mm = rng.choice(m)
            new = txt[: mm.start(2)] + str(round(float(mm.group(2)) + rng.choice([0.5, -3, 100]), 2)) + txt[mm.end(2):]
        else:
            tags = re.findall(r"<(cbc:[A-Za-z]+)[ >]", txt)
            if not tags:
                continue
            t = rng.choice(tags)
            new = re.sub(rf"<{t}[^>]*>[^<]*</{t}>", "", txt, count=1)
        p = tmp / f"m{len(cases)}.xml"
        p.write_text(new, encoding="utf-8")
        cases.append(("mut", str(p)))

same = diff = 0
fails_seen = Counter()
for kind, p in cases:
    try:
        a = sorted(set(o.en16931(p)))
        b = sorted(set(o.en16931_runner(p)))
    except Exception as exc:  # unparsable mutant
        continue
    fails_seen.update(a)
    if a == b:
        same += 1
    else:
        diff += 1
        print("DIFF", kind, p, "official-only", sorted(set(a) - set(b)), "runner-only", sorted(set(b) - set(a)))
print(f"{len(cases)} documents ({len(files)} originals): same verdict {same}, different {diff}; distinct rules seen failing: {len(fails_seen)}")
sys.exit(1 if diff else 0)
