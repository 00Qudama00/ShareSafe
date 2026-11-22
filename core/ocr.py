"""OCR wrapper: image -> list[Word] using the local Tesseract engine (no network).

Steps:
 1. grayscale, invert if the screenshot is dark mode (Tesseract prefers dark text on light)
 2. upscale small images 2x (screenshot text is often 11-14 px, too small for Tesseract)
 3. pytesseract.image_to_data -> words with boxes and confidence
 4. scale boxes back to the original image size
 5. group words into visual lines by their vertical centre. We do this ourselves because
    Tesseract puts "Phone" (left column) and the number (right column) in different blocks,
    and the detector needs them on the same line for context.
"""
from __future__ import annotations

import os
import shutil
from statistics import median

import pytesseract
from PIL import Image, ImageOps, ImageStat

from .detector import Word

MIN_CONF = 0   # tested 30 / 10 / 0 on the eval set: 0 gave the best recall with the same precision
               # (low-confidence words are often exactly the digits we need; the ML filters noise)


def _find_tesseract():
    if shutil.which("tesseract"):
        return
    for p in (r"C:\Program Files\Tesseract-OCR\tesseract.exe",
              os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe")):
        if os.path.exists(p):
            pytesseract.pytesseract.tesseract_cmd = p
            return
    raise RuntimeError("Tesseract not found. Install it (winget install UB-Mannheim.TesseractOCR).")


_find_tesseract()


def preprocess(img: Image.Image) -> tuple[Image.Image, float]:
    g = ImageOps.grayscale(img.convert("RGB"))
    if ImageStat.Stat(g).mean[0] < 110:          # dark mode
        g = ImageOps.invert(g)
    scale = 2.0 if g.height < 1500 else 1.0
    if scale != 1.0:
        g = g.resize((int(g.width * scale), int(g.height * scale)), Image.LANCZOS)
    return g, scale


def group_lines(words: list[Word]) -> list[Word]:
    """Assign Word.line by vertical overlap (reading order top -> bottom)."""
    if not words:
        return words
    mh = median(w.h for w in words)
    words.sort(key=lambda w: w.y + w.h / 2)
    line, cur_center = 0, words[0].y + words[0].h / 2
    for w in words:
        c = w.y + w.h / 2
        if abs(c - cur_center) > 0.6 * mh:
            line += 1
            cur_center = c
        w.line = line
    return words


_CONFUSABLE = str.maketrans({"O": "0", "o": "0", "Q": "0", "D": "0", "@": "0",
                              "l": "1", "I": "1", "|": "1", "S": "5", "B": "8"})


def fix_digits(token: str) -> str:
    """Fix common OCR misreads inside number-like tokens ('Q@312-7196683' -> '00312-7196683').

    Only applied when the token is mostly digits and has at most 2 letters, so normal words,
    emails and IBANs (which contain a 4-letter bank code like 'HABB') are untouched.
    """
    digits = sum(ch.isdigit() for ch in token)
    letters = sum(ch.isalpha() for ch in token)
    if digits >= 4 and digits / len(token) >= 0.6 and letters <= 2 and "." not in token:
        return token.translate(_CONFUSABLE)
    return token


def ocr_words(img: Image.Image) -> list[Word]:
    g, scale = preprocess(img)
    d = pytesseract.image_to_data(g, config="--psm 3", output_type=pytesseract.Output.DICT)
    words = []
    for i, text in enumerate(d["text"]):
        text = text.strip()
        conf = float(d["conf"][i])
        if not text or conf < MIN_CONF:
            continue
        words.append(Word(text=fix_digits(text),
                          x=int(d["left"][i] / scale), y=int(d["top"][i] / scale),
                          w=max(1, int(d["width"][i] / scale)), h=max(1, int(d["height"][i] / scale)),
                          line=0, conf=conf))
    return group_lines(words)


def ocr_text(img: Image.Image) -> str:
    """Plain text (used to verify that redacted values are really gone)."""
    g, _ = preprocess(img)
    return pytesseract.image_to_string(g, config="--psm 3")
