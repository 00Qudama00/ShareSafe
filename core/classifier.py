"""Runtime inference from models/classifier.json (no scikit-learn needed).

The browser extension implements exactly the same math in JavaScript.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from .detector import Candidate
from .features import FEATURE_NAMES, featurize

MODEL_PATH = Path(__file__).resolve().parent.parent / "models" / "classifier.json"


class SensitivityModel:
    def __init__(self, path: Path = MODEL_PATH):
        m = json.loads(Path(path).read_text(encoding="utf-8"))
        if m["feature_names"] != FEATURE_NAMES:
            raise ValueError("model was trained with a different feature set; retrain (python -m ml.train)")
        self.coef, self.b, self.threshold = m["coef"], m["intercept"], m["threshold"]

    def score(self, c: Candidate, img_w: float, img_h: float) -> float:
        z = self.b + sum(w * x for w, x in zip(self.coef, featurize(c, img_w, img_h)))
        return 1.0 / (1.0 + math.exp(-z))

    def apply(self, cands: list[Candidate], img_w: float, img_h: float) -> list[Candidate]:
        """Sets .score, .sensitive and a final .risk level on each candidate."""
        for c in cands:
            c.score = self.score(c, img_w, img_h)
            c.sensitive = c.score >= self.threshold
            if not c.sensitive:
                c.risk = "low"
            elif c.risk == "high" or c.score >= 0.9:
                c.risk = "high"
            else:
                c.risk = "medium"
        return cands
