"""Run: python -m pytest -q   (from the sharesafe/ folder)"""
import random

from core import detect, words_from_lines
from core import validators as V
from core.classifier import SensitivityModel


def test_luhn():
    assert V.luhn_valid("4111 1111 1111 1111")
    assert not V.luhn_valid("4111 1111 1111 1112")
    assert not V.luhn_valid("411111")                 # too short


def test_iban():
    iban = V.make_iban_pk("MEZN", "0012345678901234")
    assert V.iban_valid(iban)
    assert V.iban_valid(" ".join(iban[i:i + 4] for i in range(0, 24, 4)))
    broken = iban[:-1] + str((int(iban[-1]) + 1) % 10)
    assert not V.iban_valid(broken)                    # single-digit OCR error is caught
    assert not V.iban_valid(iban[:-1])                 # wrong length for PK


def test_phone_cnic():
    for p in ["0300-1234567", "03001234567", "+92 300 1234567", "+923001234567", "0092 300 1234567"]:
        assert V.pk_mobile_valid(p), p
    assert not V.pk_mobile_valid("0423-5761234")      # landline
    assert V.cnic_plausible("42101-1234567-1")
    assert not V.cnic_plausible("92101-1234567-1")    # no province 9


def test_make_luhn_generator():
    r = random.Random(1)
    assert all(V.luhn_valid(V.make_luhn("4", 16, r)) for _ in range(50))


def _cats(lines):
    return [(c.category, c.text) for c in detect(words_from_lines(lines))]


def test_detect_categories():
    iban = V.make_iban_pk("HABB", "1234567890123456")
    got = _cats(["Call 0300-1234567", "CNIC 42101-1234567-1", "IBAN " + iban,
                 "Card 4111 1111 1111 1111", "mail ali.khan@gmail.com", "Your OTP is 482913",
                 "A/C No 01234567891234"])
    assert got == [("PHONE", "0300-1234567"), ("CNIC", "42101-1234567-1"), ("IBAN", iban),
                   ("CARD", "4111 1111 1111 1111"), ("EMAIL", "ali.khan@gmail.com"),
                   ("OTP", "482913"), ("BANK_ACCOUNT", "01234567891234")]


def test_times_dates_amounts_not_otp():
    assert _cats(["Paid Rs 4,500 on 12/05/2025 at 10:45 PM"]) == []


def test_context_stays_on_line():
    c = detect(words_from_lines(["CNIC: 42101-1234567-1", "Order ID 123"]))[0]
    assert "order" not in c.context


def test_bbox_trimmed_to_match():
    # "CNIC:42101-1234567-1" is ONE OCR word; box must cover only the number part.
    c = detect(words_from_lines(["CNIC:42101-1234567-1"]))[0]
    assert c.text == "42101-1234567-1"
    assert c.bbox[0] == 10 + 50 and c.bbox[2] == 150   # 5 chars skipped * 10px, 15 chars wide


def test_model_suppresses_decoys():
    m = SensitivityModel()
    lines = ["Order # 03451234567", "Phone 0300-1234567", "Questions? support@shopease.pk",
             "Email: ali.khan@gmail.com", "Total Rs 4500"]
    words = words_from_lines(lines)
    res = {c.text: c.sensitive for c in m.apply(detect(words), 800, 200)}
    assert res["0300-1234567"] and res["ali.khan@gmail.com"]
    assert not res["03451234567"] and not res["support@shopease.pk"]


def test_iban_split_by_ocr():
    # real screen capture: Tesseract split the IBAN into two words
    got = _cats(["IBAN PK36SCBL0000001 123456702"])
    assert got == [("IBAN", "PK36SCBL0000001 123456702")]
    assert V.iban_valid("PK36SCBL0000001 123456702")


def test_new_validators():
    assert V.iban_valid("GB33 BUKB 2020 1555 5555 55")              # UK IBAN (known valid example)
    assert V.iban_valid(V.make_iban("AE", "0" * 0 + "0331234567890123456"))
    assert not V.iban_valid("GB34 BUKB 2020 1555 5555 55")          # one digit changed
    assert V.intl_phone_valid("+44 7911 123067") and V.intl_phone_valid("+1 (415) 555-0123")
    assert not V.intl_phone_valid("+92 300 1234567")                # Pakistani: the PK rule handles it
    assert not V.intl_phone_valid("+12 34")                         # too short


def test_new_rules():
    got = _cats(["Expiry 08/28 CVV 199", "Client phone +44 7911 123067", "IBAN GB33 BUKB 2020 1555 5555 55",
                 "bhai account no 1515-0779267215"])
    assert got == [("OTP", "199"), ("PHONE", "+44 7911 123067"), ("IBAN", "GB33 BUKB 2020 1555 5555 55"),
                   ("BANK_ACCOUNT", "1515-0779267215")]


def test_three_digit_numbers_need_cvv():
    assert _cats(["room 123 page 456 quiz 789"]) == []                # ordinary 3-digit numbers are ignored
    assert _cats(["CVC:482"]) == [("OTP", "482")]


def test_masked_numbers_are_marked():
    c = detect(words_from_lines(["debited from A/C ****1234"]))[0]
    assert c.text == "1234" and c.masked
    assert not detect(words_from_lines(["PIN 1234"]))[0].masked


def test_dashed_account_does_not_steal_phone_or_cnic():
    assert _cats(["Call 0321-4567890"]) == [("PHONE", "0321-4567890")]
    assert _cats(["CNIC 35202-1234567-1"]) == [("CNIC", "35202-1234567-1")]
