import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from einvoice_make.cli import main

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples"


def test_example_command_prints_a_buildable_invoice(tmp_path, capsys):
    assert main(["example"]) == 0
    f = tmp_path / "i.json"
    f.write_text(capsys.readouterr().out)
    assert main(["build", str(f), "-o", str(tmp_path / "o.xml")]) == 0
    ET.parse(tmp_path / "o.xml")


def test_build_to_stdout(capsys):
    assert main(["build", str(EX / "invoice-fr.json")]) == 0
    out = capsys.readouterr().out
    assert out.startswith("<?xml") and "<cbc:ID>INV-2026-0042</cbc:ID>" in out


def test_summary_goes_to_stderr(capsys):
    assert main(["build", str(EX / "invoice-fr.json"), "--summary"]) == 0
    cap = capsys.readouterr()
    assert "net 302.20 + VAT 57.42 = 359.62" in cap.err
    assert "<Invoice" in cap.out


def test_problems_listed_and_nothing_written(tmp_path, capsys):
    d = json.loads((EX / "invoice-fr.json").read_text())
    d["number"] = ""
    d["currency"] = "x"
    f = tmp_path / "bad.json"
    f.write_text(json.dumps(d))
    out = tmp_path / "o.xml"
    assert main(["build", str(f), "-o", str(out)]) == 1
    err = capsys.readouterr().err
    assert "2 problem(s), nothing written" in err and "number: required" in err
    assert not out.exists()


def test_rule_failure_blocks_build_but_flag_overrides(tmp_path, capsys):
    d = json.loads((EX / "invoice-fr.json").read_text())
    d["seller"]["vat_id"] = "ZZ123"
    f = tmp_path / "bad.json"
    f.write_text(json.dumps(d))
    assert main(["build", str(f)]) == 1
    assert "BR-CO-09" in capsys.readouterr().err
    assert main(["build", str(f), "--no-rule-checks"]) == 0


def test_invalid_json_and_missing_file(tmp_path, capsys):
    f = tmp_path / "x.json"
    f.write_text("{nope")
    assert main(["build", str(f)]) == 1
    assert "not valid JSON" in capsys.readouterr().err
    assert main(["build", str(tmp_path / "missing.json")]) == 1
    assert "missing.json" in capsys.readouterr().err


def test_lines_csv(tmp_path, capsys):
    out = tmp_path / "o.xml"
    assert main(["build", str(EX / "invoice-no-lines.json"), "--lines", str(EX / "lines.csv"), "-o", str(out), "--summary"]) == 0
    assert "net 1871.00 + VAT 430.33 = 2301.33" in capsys.readouterr().err
    assert len(ET.parse(out).getroot().findall("{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}InvoiceLine")) == 3


def test_missing_csv(capsys):
    assert main(["build", str(EX / "invoice-no-lines.json"), "--lines", "nope.csv"]) == 1
    assert "nope.csv" in capsys.readouterr().err


def test_advisory_printed_but_build_succeeds(capsys):
    assert main(["build", str(EX / "credit-note.json")]) == 0
    assert "warning: BR-CO-25" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["invoice-fr", "domestic-de", "reverse-charge", "credit-note"])
def test_committed_examples_are_up_to_date(name, capsys):
    assert main(["build", str(EX / f"{name}.json")]) == 0
    assert capsys.readouterr().out == (EX / f"{name}.xml").read_text()


def test_from_csv_example_is_up_to_date(capsys):
    assert main(["build", str(EX / "invoice-no-lines.json"), "--lines", str(EX / "lines.csv")]) == 0
    assert capsys.readouterr().out == (EX / "from-csv.xml").read_text()


def test_version(capsys):
    with pytest.raises(SystemExit):
        main(["--version"])
    assert "einvoice-make 0.2.0" in capsys.readouterr().out
