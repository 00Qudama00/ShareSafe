"""How a detected value is matched to a ground-truth value.

Used by BOTH the image evaluation (ml/evaluate_images.py) and the OCR-based training labels
(ml/train.py), so training and scoring always count a "hit" the same way.
"""
import difflib
import re


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9@.]", "", s.lower())


def same(a: str, b: str) -> bool:
    """True if two values are the same, allowing small OCR differences."""
    a, b = norm(a), norm(b)
    if not a or not b:
        return False
    if a == b or (len(a) >= 6 and (a in b or b in a)):
        return True
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.85    # tolerate 1-2 OCR misreads


def still_readable(value: str, text: str) -> bool:
    v, t = norm(value), norm(text)
    return len(v) >= 4 and v in t
