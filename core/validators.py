"""Checksum / format validators used by the detection rules.

Every function takes a raw matched string and returns bool. They never raise.
"""
import re

_DIGITS = re.compile(r"\D")


def digits_only(s: str) -> str:
    return _DIGITS.sub("", s)


def luhn_valid(s: str) -> bool:
    """Luhn (mod-10) check used by payment cards. Requires 13-19 digits."""
    d = digits_only(s)
    if not 13 <= len(d) <= 19:
        return False
    total = 0
    for i, ch in enumerate(reversed(d)):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


# Country -> total IBAN length (Pakistan + countries Pakistani users often get paid from / send to).
# Keep in sync with IBAN_LENGTHS in extension-source/src/detector.js.
IBAN_LENGTHS = {"PK": 24, "AE": 23, "SA": 24, "GB": 22, "DE": 22, "TR": 26, "FR": 27, "NL": 18,
                "IT": 27, "ES": 24, "QA": 29, "BH": 22, "KW": 30, "OM": 23, "IE": 22, "BE": 16}


def iban_valid(s: str) -> bool:
    """ISO 13616 IBAN check: correct length for country + mod-97 == 1."""
    iban = re.sub(r"\s", "", s).upper()
    if len(iban) < 15 or not iban[:2].isalpha() or not iban[2:4].isdigit():
        return False
    expected = IBAN_LENGTHS.get(iban[:2])
    if expected is not None and len(iban) != expected:
        return False
    if not iban.isalnum():
        return False
    rearranged = iban[4:] + iban[:4]
    numeric = "".join(str(int(c, 36)) for c in rearranged)
    return int(numeric) % 97 == 1


def pk_mobile_valid(s: str) -> bool:
    """Pakistani mobile: 03XX-XXXXXXX, +92 3XX XXXXXXX, 0092..., 92...

    Mobile operator prefixes are 030x-034x (Jazz/Zong/Ufone/Telenor/SCO).
    """
    d = digits_only(s)
    if d.startswith("0092"):
        d = "0" + d[4:]
    elif d.startswith("92") and len(d) == 12:
        d = "0" + d[2:]
    return len(d) == 11 and d.startswith("03") and d[2] in "01234"


def intl_phone_valid(s: str) -> bool:
    """Foreign phone number written with a + country code (not +92): 8 to 15 digits (ITU E.164)."""
    t = s.strip()
    d = digits_only(t)
    return t.startswith("+") and not d.startswith("92") and 8 <= len(d) <= 15


def cnic_plausible(s: str) -> bool:
    """CNIC: 13 digits, first digit is the province code (1-7)."""
    d = digits_only(s)
    return len(d) == 13 and d[0] in "1234567"


def make_iban_pk(bank: str, account16: str) -> str:
    """Build a checksum-valid Pakistani IBAN (used by the dataset generator and tests)."""
    assert len(bank) == 4 and len(account16) == 16
    body = bank.upper() + account16
    numeric = "".join(str(int(c, 36)) for c in body + "PK00")
    check = 98 - int(numeric) % 97
    return f"PK{check:02d}{body}"


def make_iban(country: str, bban: str) -> str:
    """Build a checksum-valid IBAN for any country from its BBAN part (generator/tests)."""
    body = bban.upper()
    numeric = "".join(str(int(c, 36)) for c in body + country.upper() + "00")
    check = 98 - int(numeric) % 97
    return f"{country.upper()}{check:02d}{body}"


def make_luhn(prefix: str, length: int, rnd) -> str:
    """Build a Luhn-valid number with the given prefix (generator/tests)."""
    body = prefix + "".join(str(rnd.randint(0, 9)) for _ in range(length - len(prefix) - 1))
    for check in "0123456789":
        if luhn_valid(body + check):
            return body + check
    raise RuntimeError("unreachable")
