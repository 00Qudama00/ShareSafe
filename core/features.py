"""Feature extraction for the sensitivity classifier.

Kept deliberately simple (binary / scaled numeric features, fixed vocabulary) so the
exact same computation can be re-implemented in JavaScript for the browser extension
(extension-source/src/detector.js, checked by tests/test_parity.py). The feature names and the
vocabulary are exported inside the model JSON.
"""
from __future__ import annotations

from .detector import CATEGORIES, KW, Candidate
from . import validators as V

# digit-count groups: a CVV has 3 digits, an OTP 4-8, a phone 11-12, a CNIC 13, a card 15-16 ...
LENGTH_GROUPS = [(3, 3), (4, 4), (5, 6), (7, 9), (10, 12), (13, 13), (14, 16), (17, 99)]


def vocabulary() -> list[str]:
    vocab = set(KW["negative"]) | set(KW.get("extra_vocab", []))
    for words in KW["positive"].values():
        vocab |= set(words)
    return sorted(vocab)


VOCAB = vocabulary()


def feature_names() -> list[str]:
    names = [f"cat_{c}" for c in CATEGORIES]
    names += ["rule_valid", "pos_kw", "neg_kw", "pos_and_not_neg", "n_digits", "has_sep",
              "role_email", "is_year", "masked", "intl_phone"]
    names += [f"len_{a}_{b}" for a, b in LENGTH_GROUPS]
    names += [f"w_{t}" for t in VOCAB]
    return names


FEATURE_NAMES = feature_names()


def featurize(c: Candidate, img_w: float = 0, img_h: float = 0) -> list[float]:
    # Position features and a context-length feature were tried and removed: on synthetic layouts they let the model
    # memorise template geometry (in-distribution F1=1.0, but meaningless). img_w/img_h kept
    # in the signature for future use with real screenshots.
    f = [1.0 if c.category == cat else 0.0 for cat in CATEGORIES]
    digits = V.digits_only(c.text)
    nd = len(digits)
    local = c.text.split("@")[0].strip().lower() if c.category == "EMAIL" else ""
    f += [
        1.0 if c.rule_valid else 0.0,
        1.0 if c.pos_kw else 0.0,
        1.0 if c.neg_kw else 0.0,
        1.0 if (c.pos_kw and not c.neg_kw) else 0.0,
        min(nd, 24) / 24.0,
        1.0 if any(ch in c.text for ch in " -") else 0.0,
        1.0 if local in KW["role_email_locals"] else 0.0,
        1.0 if nd == 4 and digits == c.text and 1950 <= int(digits) <= 2035 else 0.0,
        1.0 if c.masked else 0.0,
        1.0 if c.category == "PHONE" and c.text.startswith("+") and not digits.startswith("92") else 0.0,
    ]
    f += [1.0 if c.category != "EMAIL" and a <= nd <= b else 0.0 for a, b in LENGTH_GROUPS]
    ctx = set(c.context)
    f += [1.0 if t in ctx else 0.0 for t in VOCAB]
    return f
