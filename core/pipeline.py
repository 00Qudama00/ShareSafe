"""Glue: image -> OCR -> rules -> ML -> findings. Used by the CLI and the desktop app."""
from __future__ import annotations

from PIL import Image

from .classifier import SensitivityModel
from .detector import Candidate, detect
from .ocr import ocr_words

_model: SensitivityModel | None = None


def model() -> SensitivityModel:
    global _model
    if _model is None:
        _model = SensitivityModel()
    return _model


def scan_image(img: Image.Image, use_ml: bool = True) -> list[Candidate]:
    words = ocr_words(img)
    cands = detect(words)
    if use_ml:
        model().apply(cands, img.width, img.height)
    else:                       # rules-only mode (for comparison in the evaluation)
        for c in cands:
            c.sensitive = c.rule_valid
            c.risk = c.risk if c.rule_valid else "low"
    return cands
