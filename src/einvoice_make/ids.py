"""Check-digit routines for identifiers that Peppol validates (no dependencies)."""

from __future__ import annotations


def gs1_ok(s: str) -> bool:
    """GS1 mod-10 check digit (GLN, GTIN): weights 3,1,3,1... counted from the digit next to the check digit."""
    if not s.isdigit() or len(s) < 2:
        return False
    body, check = s[:-1], int(s[-1])
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return (10 - total % 10) % 10 == check


def luhn_ok(s: str) -> bool:
    """Luhn mod-10 (Swedish organisation numbers)."""
    if not s.isdigit():
        return False
    total = 0
    for i, d in enumerate(reversed(s)):
        n = int(d) * (2 if i % 2 == 1 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def be_enterprise_ok(s: str) -> bool:
    """Belgian enterprise number: 8 digits followed by 97 - (first 8 mod 97)."""
    if not (s.isdigit() and len(s) == 10):
        return False
    return int(s[8:]) == 97 - int(s[:8]) % 97


def no_orgnr_ok(s: str) -> bool:
    """Norwegian organisation number: 9 digits, mod-11 with weights 3,2,7,6,5,4,3,2."""
    if not (s.isdigit() and len(s) == 9):
        return False
    w = (3, 2, 7, 6, 5, 4, 3, 2)
    r = sum(int(d) * k for d, k in zip(s[:8], w)) % 11
    check = 0 if r == 0 else 11 - r
    return check != 10 and check == int(s[8])


def iban_ok(s: str) -> bool:
    """ISO 13616 IBAN: shape, length 15..34 and mod-97 == 1 (country-specific lengths are not checked)."""
    s = s.replace(" ", "").upper()
    if not (15 <= len(s) <= 34 and s[:2].isalpha() and s[2:4].isdigit() and s.isalnum()):
        return False
    moved = s[4:] + s[:4]
    num = "".join(str(int(c, 36)) for c in moved)
    return int(num) % 97 == 1
