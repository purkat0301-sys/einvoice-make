from einvoice_make.ids import be_enterprise_ok, gs1_ok, iban_ok, luhn_ok, no_orgnr_ok


def test_gs1_known_values():
    assert gs1_ok("4006381333931")
    assert gs1_ok("5060012345679")
    assert not gs1_ok("5060012345674")
    assert not gs1_ok("abc")
    assert not gs1_ok("5")


def test_luhn():
    assert luhn_ok("5560360793")
    assert not luhn_ok("5560360794")
    assert not luhn_ok("55603607a3")


def test_belgian_enterprise_number():
    assert be_enterprise_ok("0403019261")
    assert not be_enterprise_ok("0403019262")
    assert not be_enterprise_ok("403019261")


def test_norwegian_orgnr():
    assert no_orgnr_ok("923609016")
    assert not no_orgnr_ok("923609017")
    assert not no_orgnr_ok("92360901")


def test_iban():
    assert iban_ok("DE89 3704 0044 0532 0130 00")
    assert iban_ok("GB82WEST12345698765432")
    assert iban_ok("NL91ABNA0417164300")
    assert not iban_ok("DE89370400440532013001")
    assert not iban_ok("DE89")
    assert not iban_ok("1234567890123456")
