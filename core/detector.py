"""Rule-based candidate detection over OCR words.

Input : a list of Word objects (text + bounding box + line id), i.e. what OCR gives us.
Output: a list of Candidate objects, one per suspicious span, each with
        - category          (PHONE, EMAIL, CNIC, IBAN, BANK_ACCOUNT, CARD, OTP)
        - rule_valid        (does the strict rule / checksum pass?)
        - bbox              (pixel box to redact, trimmed to the matched characters)
        - context tokens    (words around the span, used by the ML classifier)

Design choice: the regexes are deliberately *recall-oriented* (they over-generate).
The strict rule (checksum / keyword) gives the "rules only" decision, and the ML
classifier gives the "rules + ML" decision. Both are evaluated in ml/train.py.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import validators as V

_SHARED = Path(__file__).resolve().parent.parent / "shared" / "keywords.json"
KW = json.loads(_SHARED.read_text(encoding="utf-8"))

CATEGORIES = ["PHONE", "EMAIL", "CNIC", "IBAN", "BANK_ACCOUNT", "CARD", "OTP"]
# Lower number = preferred when two categories claim the same span.
PRIORITY = {"EMAIL": 0, "IBAN": 1, "CNIC": 2, "CARD": 3, "PHONE": 4, "BANK_ACCOUNT": 5, "OTP": 6}
BASE_RISK = {"CNIC": "high", "CARD": "high", "IBAN": "high", "BANK_ACCOUNT": "high",
             "OTP": "high", "PHONE": "medium", "EMAIL": "medium"}

# NOTE: keep these in sync with extension-source/src/detector.js (tests/test_parity checks it).
# A list (not a dict) because some categories have more than one pattern. Order matters for ties.
PATTERNS = [
    # OCR often splits an email at the "@" ("ali.khan @gmail.com"): one space is allowed on each side
    ("EMAIL", re.compile(r"[A-Za-z0-9._%+-]+ ?@ ?[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")),
    # ... or drops / misreads the ending ("ali@hotmail", "ali@proton,me"): no space allowed here
    ("EMAIL", re.compile(r"[A-Za-z0-9._%+-]{3,}@[A-Za-z][A-Za-z0-9-]{2,}(?:\.[A-Za-z0-9-]+)*\.?(?![A-Za-z0-9-])")),
    # Pakistani IBAN; account digits may contain one stray space anywhere (OCR often splits it)
    ("IBAN", re.compile(r"\bPK\d{2} ?[A-Z]{4}(?: ?\d){16}\b", re.I)),
    # other countries' IBANs (UK, UAE, Saudi, Qatar ...): confirmed later by length + mod-97
    ("IBAN", re.compile(r"\b(?!PK)[A-Z]{2}\d{2} ?[A-Z0-9]{4}(?: ?[A-Z0-9]{1,4}){2,7}\b")),
    ("PHONE", re.compile(r"(?<![\d+])(?:(?:\+|00)?92[ -]?|0)3\d{2}[ -]?\d{3}[ -]?\d{4}(?!\d)")),
    # foreign numbers written with a + country code (not +92)
    ("PHONE", re.compile(r"(?<![\w+])\+(?!92)\d{1,3}[ -]?(?:\(\d{1,4}\)[ -]?)?\d{2,5}(?:[ -]?\d{2,5}){1,4}(?!\d)")),
    ("CNIC", re.compile(r"(?<!\d)\d{5}[ -]?\d{7}[ -]?\d(?!\d)")),
    ("CARD", re.compile(r"(?<!\d)(?:\d{4}[ -]?){3}\d{1,7}(?!\d)|(?<!\d)\d{4}[ -]?\d{6}[ -]?\d{5}(?!\d)")),
    ("BANK_ACCOUNT", re.compile(r"(?<![\d-])\d{10,20}(?![\d-])")),
    # dashed bank formats, e.g. 1515-0779267215 or 0123-45678901-03
    ("BANK_ACCOUNT", re.compile(r"(?<![\d-])\d{3,5}-\d{6,12}(?:-\d{1,3})?(?![\d-])")),
    # 4-8 digit codes; 3-digit codes are kept only right after CVV / CVC (see CVV_WORDS)
    # a colon is only refused BETWEEN digits (times like 10:45), so "OTP:482913" / "PIN:1234" still count
    ("OTP", re.compile(r"(?<![\w.,/-])(?<!\d:)\d{3,8}(?![\w,/-])(?!:\d)(?!\.\d)")),
]
# "cvv" plus the ways OCR misreads it in small fonts (the two v's merge into a w)
CVV_WORDS = {"cvv", "cvc", "csc", "cid", "cw", "cwv", "cvwv", "cve", "cv", "cvw", "ccv"}
_MASKED = re.compile(r"[*xX•]{2,}[ -]?$")       # "****1234", "XXXX-1234": already hidden by the sender

_TOKEN = re.compile(r"[a-z]+")


@dataclass
class Word:
    text: str
    x: int
    y: int
    w: int
    h: int
    line: int
    conf: float = 100.0


@dataclass
class Candidate:
    category: str
    text: str
    line: int
    char_start: int          # offset in the line string
    char_end: int
    word_start: int          # global word index (reading order)
    word_end: int            # inclusive
    bbox: tuple              # (x, y, w, h)
    rule_valid: bool
    context: list = field(default_factory=list)
    pos_kw: bool = False
    neg_kw: bool = False
    masked: bool = False            # "****1234": the visible part follows mask characters
    score: float | None = None      # ML probability of being sensitive
    sensitive: bool | None = None   # final decision
    risk: str = "medium"

    def to_dict(self):
        d = self.__dict__.copy()
        d["bbox"] = list(self.bbox)
        return d


def tokens_of(text: str) -> list[str]:
    return _TOKEN.findall(text.lower().replace("a/c", "ac"))


def _strict_rule(cat: str, text: str, pos_kw: bool) -> bool:
    if cat == "EMAIL":
        return True
    if cat == "IBAN":
        return V.iban_valid(text)
    if cat == "PHONE":
        return V.pk_mobile_valid(text) or (V.intl_phone_valid(text) and pos_kw)
    if cat == "CNIC":
        return V.cnic_plausible(text)
    if cat == "CARD":
        return V.luhn_valid(text)
    if cat in ("BANK_ACCOUNT", "OTP"):
        return pos_kw          # these are only "rule positive" with a supporting keyword nearby
    return False


def _sub_box(word: Word, start: int, end: int) -> tuple:
    """Proportional horizontal slice of a word box for chars [start, end)."""
    n = max(len(word.text), 1)
    x0 = word.x + int(word.w * start / n)
    x1 = word.x + int(word.w * end / n + 0.5)   # floor(x+0.5), same as the JS port (not banker's round)
    return x0, word.y, max(x1 - x0, 1), word.h


def _union(boxes):
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[0] + b[2] for b in boxes)
    y1 = max(b[1] + b[3] for b in boxes)
    return x0, y0, x1 - x0, y1 - y0


def order_words(words: list[Word]) -> list[Word]:
    return sorted(words, key=lambda w: (w.line, w.x))


def detect(words: list[Word]) -> list[Candidate]:
    words = order_words(words)
    # Build one string per line, remembering which chars belong to which word.
    lines: dict[int, list[int]] = {}
    for gi, w in enumerate(words):
        lines.setdefault(w.line, []).append(gi)

    all_tokens = [tokens_of(w.text) for w in words]
    nb, na = KW["context_before"], KW["context_after"]
    neg_set = set(KW["negative"])

    results: list[Candidate] = []
    for line_id, gidx in lines.items():
        text_parts, spans, pos = [], [], 0
        for gi in gidx:
            t = words[gi].text
            spans.append((pos, pos + len(t), gi))
            text_parts.append(t)
            pos += len(t) + 1
        line_text = " ".join(text_parts)

        raw = []
        for cat, pat in PATTERNS:
            for m in pat.finditer(line_text):
                s, e = m.start(), m.end()
                n_dig = len(V.digits_only(m.group()))
                if cat == "CARD" and not 13 <= n_dig <= 19:
                    continue
                if cat == "PHONE" and m.group().startswith("+") and not 8 <= n_dig <= 15:
                    continue
                if cat == "BANK_ACCOUNT" and not 10 <= n_dig <= 20:
                    continue
                if cat == "IBAN" and len(re.sub(r"\s", "", m.group())) < 15:
                    continue
                covered = [(ws, we, gi) for ws, we, gi in spans if ws < e and we > s]
                if not covered:
                    continue
                g0, g1 = covered[0][2], covered[-1][2]
                # context = tokens of words before / after the span (reading order)
                # before: same line or the line just above (labels often sit above values);
                # after : same line only.
                starts_line = g0 == gidx[0]
                min_line = line_id - 1 if starts_line else line_id
                ctx_before = [t for gi in range(max(0, g0 - nb), g0)
                              if min_line <= words[gi].line <= line_id for t in all_tokens[gi]]
                ctx_after = [t for gi in range(g1 + 1, min(len(words), g1 + 1 + na))
                             if words[gi].line == line_id for t in all_tokens[gi]]
                # letters glued to the match inside the same word (e.g. "CNIC:4210...") count as context
                glued = []
                for ws, we, gi in covered:
                    glued += tokens_of(line_text[ws:max(ws, s)]) + tokens_of(line_text[min(we, e):we])
                if cat == "OTP" and n_dig == 3 and not CVV_WORDS & set(glued + ctx_before[-2:]):
                    continue                     # a 3-digit number is only a code right after CVV / CVC
                context = ctx_before + glued + ctx_after
                ctx_set = set(context)
                pos_kw = bool(ctx_set & set(KW["positive"][cat]))
                neg_kw = bool(ctx_set & neg_set)
                boxes = [_sub_box(words[gi], max(s, ws) - ws, min(e, we) - ws) for ws, we, gi in covered]
                raw.append(Candidate(
                    category=cat, text=m.group(), line=line_id, char_start=s, char_end=e,
                    word_start=g0, word_end=g1, bbox=_union(boxes),
                    rule_valid=_strict_rule(cat, m.group(), pos_kw),
                    context=context, pos_kw=pos_kw, neg_kw=neg_kw,
                    masked=bool(_MASKED.search(line_text[max(0, s - 8):s])),
                    risk=BASE_RISK[cat]))

        # Resolve overlaps: longest span, then strict-rule pass, then keyword, then priority.
        raw.sort(key=lambda c: (-(c.char_end - c.char_start), not c.rule_valid, not c.pos_kw, PRIORITY[c.category]))
        taken: list[tuple[int, int]] = []
        for c in raw:
            if any(c.char_start < e and c.char_end > s for s, e in taken):
                continue
            taken.append((c.char_start, c.char_end))
            results.append(c)

    results.sort(key=lambda c: (c.line, c.char_start))
    return results


def words_from_lines(lines: list[str], line_height: int = 30, char_w: int = 10) -> list[Word]:
    """Helper: fake OCR output for plain text (tests, dataset generation, extension test page)."""
    out = []
    for li, line in enumerate(lines):
        x = 10
        for tok in line.split(" "):
            if tok:
                out.append(Word(tok, x, 10 + li * line_height, len(tok) * char_w, line_height - 8, li))
            x += (len(tok) + 1) * char_w
    return out
