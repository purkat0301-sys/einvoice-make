"""Run every example in examples/ through the three external validators and print one line each."""

from __future__ import annotations

import sys
from pathlib import Path

from oracles import Oracles

root = Path(__file__).resolve().parents[1]
o = Oracles()
bad = 0
w = max(len(p.name) for p in (root / "examples").glob("*.xml"))
for f in sorted((root / "examples").glob("*.xml")):
    peppol = "Peppol" in f.read_text() or "peppol" in f.read_text()
    x, e = o.xsd(str(f)), o.en16931(str(f))
    p = o.peppol(str(f)) if peppol else None
    ok = not x and not e and not p
    bad += not ok
    print(f"{f.name:<{w}}  UBL 2.1 XSD: {'ok' if not x else x}  EN 16931: {'ok' if not e else e}  Peppol BIS 3: {'ok' if p == [] else ('n/a' if p is None else p)}")
sys.exit(1 if bad else 0)
