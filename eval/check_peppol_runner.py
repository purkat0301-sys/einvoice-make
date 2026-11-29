"""Check our Schematron translator against OpenPEPPOL's own unit tests.

Every ``unit-UBL-*`` test set in the OpenPEPPOL validation-artefact repository holds small
documents labelled with the rule that must fire (``<error>``/``<warning>``) or must not
(``<success>``).  Those labels come from the rule authors, not from this project.
"""

from __future__ import annotations

import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import re

from oracles import CORPUS, PEPPOL_SCH, Oracles

NS = "{http://difi.no/xsd/vefa/validator/1.0}"
o = Oracles()
KNOWN = set(re.findall(r'<assert id="([^"]+)"', PEPPOL_SCH.read_text(encoding="utf-8")))
tmp = Path(tempfile.mkdtemp())
ok = bad = skipped = 0
for f in sorted((CORPUS / "einvoice/peppol/rules").glob("unit-UBL-*/*.xml")):
    try:
        ts = ET.parse(f).getroot()
    except ET.ParseError:
        continue
    if "ubl" not in ts.get("configuration", ""):
        continue
    for n, t in enumerate(ts.findall(NS + "test")):
        doc = [c for c in t if not c.tag.startswith(NS)]
        if not doc:
            continue
        asr = t.find(NS + "assert")
        want_fail = {e.text.strip() for tag in ("error", "warning") for e in asr.findall(NS + tag)}
        want_pass = {e.text.strip() for e in asr.findall(NS + "success")}
        p = tmp / f"{f.stem}-{n}.xml"
        ET.ElementTree(doc[0]).write(p, encoding="utf-8", xml_declaration=True)
        got = set(o.peppol(str(p)))
        want_fail &= KNOWN  # ids the Peppol .sch defines; EN16931 core ids are out of scope here
        want_pass &= KNOWN
        if not (want_fail or want_pass):
            skipped += 1
            continue
        good = want_fail <= got and not (want_pass & got)
        if good:
            ok += 1
        else:
            bad += 1
            print(f"MISMATCH {f.name}#{n}: expected fail {sorted(want_fail)} pass {sorted(want_pass)}; got {sorted(got)}")
print(f"OpenPEPPOL unit tests (UBL): {ok} agree, {bad} disagree, {skipped} not applicable")
sys.exit(1 if bad else 0)
