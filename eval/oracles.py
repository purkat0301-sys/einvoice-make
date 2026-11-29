"""External validators used as oracles (not part of the installed package).

* XSD:      OASIS UBL 2.1 schemas, via ``xmlschema``.
* EN16931:  the official compiled Schematron (ConnectingEurope/eInvoicing-EN16931
            ``EN16931-UBL-validation.xslt``), run with Saxon (``saxonche``).
* Peppol:   OpenPEPPOL's ``PEPPOL-EN16931-UBL.sch``, run by ``schematron_to_xslt``
            below -- a ~60-line Schematron-to-XSLT translator written for this
            eval.  It is itself checked against the official compiled stylesheet
            (``check_runner.py``) before its verdicts are trusted.

Paths come from the environment so nothing from the corpora is stored here.
"""

from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path

CORPUS = Path(os.environ.get("EINVOICE_CORPUS", "/workspace/forge/corpus"))
XSLT = CORPUS / "einvoice/en16931/ubl/xslt/EN16931-UBL-validation.xslt"
PEPPOL_SCH = CORPUS / "einvoice/peppol/rules/sch/PEPPOL-EN16931-UBL.sch"
CEN_SCH = CORPUS / "einvoice/en16931/ubl/schematron/preprocessed/EN16931-UBL-validation-preprocessed.sch"
XSD_DIR = CORPUS / "ubl21/xsd/maindoc"

SCH = "http://purl.oclc.org/dsdl/schematron"
XSL = "http://www.w3.org/1999/XSL/Transform"


def schematron_to_xslt(sch_path: Path) -> str:
    """Translate a Schematron file with XPath2 asserts into one XSLT 2.0 stylesheet.

    Supports: ns, schema/pattern/rule lets, patterns, rules (first matching rule per
    node and pattern wins), asserts and reports (no abstract patterns, no includes),
    plus ``xsl:function`` / ``xsl:variable`` children, which are copied verbatim.
    Output is one ``<f role=.. id=..>`` element per failed assert / fired report.
    """
    tree = ET.parse(sch_path)
    root = tree.getroot()
    q = lambda t: f"{{{SCH}}}{t}"  # noqa: E731
    nss = {n.get("prefix"): n.get("uri") for n in root.iter(q("ns"))}
    out = ['<xsl:stylesheet version="2.0" xmlns:xsl="%s" xmlns:xs="http://www.w3.org/2001/XMLSchema"' % XSL]
    for p, u in nss.items():
        if p not in ("xs",):
            out.append(f' xmlns:{p}="{u}"')
    out.append(' exclude-result-prefixes="#all">\n<xsl:output method="xml"/>\n')

    def esc(s: str) -> str:
        return s.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")

    for ch in root:
        if ch.tag == q("let"):
            out.append(f'<xsl:variable name="{ch.get("name")}" select="{esc(ch.get("value"))}"/>\n')
        elif ch.tag.startswith("{" + XSL + "}"):
            out.append(ET.tostring(ch, encoding="unicode"))
    patterns = [c for c in root if c.tag == q("pattern")]
    out.append('<xsl:template match="/">\n<out>\n')
    for i in range(len(patterns)):
        out.append(f'<xsl:apply-templates select="/" mode="P{i}"/>\n')
    out.append("</out>\n</xsl:template>\n")
    for i, pat in enumerate(patterns):
        out.append(f'<xsl:template match="text()|comment()|processing-instruction()" mode="P{i}" priority="-1000"/>\n')
        out.append(f'<xsl:template match="*|/" mode="P{i}" priority="-999"><xsl:apply-templates select="@*|node()" mode="P{i}"/></xsl:template>\n')
        out.append(f'<xsl:template match="@*" mode="P{i}" priority="-999"/>\n')
        for lt in (c for c in pat if c.tag == q("let")):  # global, so rule contexts may use them
            out.append(f'<xsl:variable name="{lt.get("name")}" select="{esc(lt.get("value"))}"/>\n')
        for j, rule in enumerate([c for c in pat if c.tag == q("rule")]):
            out.append(f'<xsl:template match="{esc(rule.get("context"))}" mode="P{i}" priority="{1000 - j}">\n')
            for lt in [c for c in rule if c.tag == q("let")]:
                out.append(f'<xsl:variable name="{lt.get("name")}" select="{esc(lt.get("value"))}"/>\n')
            for a in rule:
                if a.tag == q("assert"):
                    out.append(f'<xsl:if test="not({esc(a.get("test"))})"><f id="{a.get("id") or ""}" flag="{a.get("flag") or ""}"/></xsl:if>\n')
                elif a.tag == q("report"):
                    out.append(f'<xsl:if test="{esc(a.get("test"))}"><f id="{a.get("id") or ""}" flag="{a.get("flag") or ""}"/></xsl:if>\n')
            out.append(f'<xsl:apply-templates select="@*|node()" mode="P{i}"/>\n</xsl:template>\n')
    out.append("</xsl:stylesheet>\n")
    return "".join(out)


class Oracles:
    def __init__(self) -> None:
        from saxonche import PySaxonProcessor
        import xmlschema

        self._proc = PySaxonProcessor(license=False)
        xp = self._proc.new_xslt30_processor()
        self._en = xp.compile_stylesheet(stylesheet_file=str(XSLT))
        tmp = Path(os.environ.get("TMPDIR", "/tmp")) / "peppol_sch_runner.xsl"
        tmp.write_text(schematron_to_xslt(PEPPOL_SCH), encoding="utf-8")
        self._peppol = xp.compile_stylesheet(stylesheet_file=str(tmp))
        tmp2 = Path(os.environ.get("TMPDIR", "/tmp")) / "cen_sch_runner.xsl"
        tmp2.write_text(schematron_to_xslt(CEN_SCH), encoding="utf-8")
        self._cen_runner = xp.compile_stylesheet(stylesheet_file=str(tmp2))
        self._xsd = {
            "Invoice": xmlschema.XMLSchema(str(XSD_DIR / "UBL-Invoice-2.1.xsd")),
            "CreditNote": xmlschema.XMLSchema(str(XSD_DIR / "UBL-CreditNote-2.1.xsd")),
        }

    def xsd(self, path: str) -> list[str]:
        kind = ET.parse(path).getroot().tag.split("}")[1]
        return [str(e.reason or e)[:200] for e in self._xsd[kind].iter_errors(path)]

    def en16931(self, path: str, warnings: bool = True) -> list[str]:
        """Failed-assert ids from the official compiled stylesheet."""
        out = self._en.transform_to_string(source_file=path)
        res = []
        for m in re.finditer(r'<svrl:failed-assert([^>]*)>', out):
            attrs = m.group(1)
            fid = re.search(r'\sid="([^"]+)"', attrs).group(1)
            flag = re.search(r'\sflag="([^"]*)"', attrs)
            if warnings or not flag or flag.group(1) == "fatal":
                res.append(fid)
        return res

    def en16931_runner(self, path: str) -> list[str]:
        out = self._cen_runner.transform_to_string(source_file=path)
        return re.findall(r'<f id="([^"]*)"', out)

    def peppol(self, path: str, warnings: bool = True) -> list[str]:
        out = self._peppol.transform_to_string(source_file=path)
        return [i for i, fl in re.findall(r'<f id="([^"]*)" flag="([^"]*)"', out) if warnings or fl in ("fatal", "")]
