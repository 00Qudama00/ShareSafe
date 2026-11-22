"""Train + evaluate the sensitivity classifier.

    python -m ml.generate_dataset        # large text dataset  -> data/synthetic.jsonl.gz
    python -m ml.build_ocr_training      # real OCR screenshots -> data/ocr_train.jsonl.gz
    python -m ml.train

Training data = (a) clean text documents (many styles and value formats) + (b) screenshots read by
real Tesseract OCR, so the model also learns OCR mistakes (split IBANs, misread digits ...).
OCR examples get double weight because that is what the app really sees.

Model strength (C) and the decision threshold are chosen with 5-fold cross validation on the
OCR training screenshots, using F2 (recall counts more: missing a CNIC is worse than one extra box).

Compares, on the same candidates:
    rules-only   : candidate flagged iff its strict rule passes (checksum / keyword)
    rules + LR   : Logistic Regression probability >= tuned threshold   (exported, used by the app)
    rules + RF   : Random Forest (comparison only; not exported)
on: text test split, HELD-OUT styles never used in training, and held-back real-OCR screenshots.

Exports models/classifier.json (LR weights), used by BOTH the desktop app and the extension.
"""
from __future__ import annotations

import json
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold

from core.detector import CATEGORIES, Word, detect, words_from_lines
from core.features import FEATURE_NAMES, VOCAB, featurize
from ml.generate_dataset import open_jsonl
from ml.matching import same

ROOT = Path(__file__).resolve().parent.parent
OCR_WEIGHT = 2.0
C_GRID = [0.25, 0.5, 1.0, 2.0, 4.0]


# ---------------- labelled candidates ----------------
def text_rows(doc):
    """Candidates from clean text, labelled by character overlap with the generator's sensitive spans."""
    words = words_from_lines(doc["lines"])
    sens = [s for s in doc["spans"] if s[4]]
    rows = []
    for c in detect(words):
        hit = [s for s in sens if s[0] == c.line and c.char_start < s[2] and c.char_end > s[1]]
        rows.append((c, featurize(c), 1 if hit else 0, hit[0][3] if hit else None))
    return rows


def ocr_rows(rec):
    """Candidates from real OCR words, labelled by matching the true value (same rule as the evaluation)."""
    words = [Word(t, x, y, w, h, line) for t, x, y, w, h, line in rec["words"]]
    sens = [it for it in rec["items"] if it["sensitive"]]
    rows = []
    for c in detect(words):
        hit = [it for it in sens if same(c.text, it["value"])]
        rows.append((c, featurize(c), 1 if hit else 0, hit[0]["category"] if hit else None))
    return rows


def build(docs, fn):
    X, y, meta = [], [], []
    for doc in docs:
        for c, f, lab, gt_cat in fn(doc):
            X.append(f)
            y.append(lab)
            meta.append((c, gt_cat))
    return np.array(X, dtype=np.float32).reshape(-1, len(FEATURE_NAMES)), np.array(y), meta


# ---------------- metrics ----------------
def prf(y_true, y_pred):
    tp = int(((y_true == 1) & (y_pred == 1)).sum())
    fp = int(((y_true == 0) & (y_pred == 1)).sum())
    fn = int(((y_true == 1) & (y_pred == 0)).sum())
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f1, 4), "tp": tp, "fp": fp, "fn": fn}


def per_category(y_true, y_pred, meta):
    """Recall grouped by TRUE category, false positives grouped by PREDICTED category."""
    out = defaultdict(lambda: {"tp": 0, "fn": 0, "fp": 0})
    for yt, yp, (c, gt_cat) in zip(y_true, y_pred, meta):
        if yt == 1:
            out[gt_cat]["tp" if yp else "fn"] += 1
        elif yp:
            out[c.category]["fp"] += 1
    res = {}
    for cat in CATEGORIES:
        d = out[cat]
        p = d["tp"] / (d["tp"] + d["fp"]) if d["tp"] + d["fp"] else 0.0
        r = d["tp"] / (d["tp"] + d["fn"]) if d["tp"] + d["fn"] else 0.0
        res[cat] = {**d, "precision": round(p, 3), "recall": round(r, 3)}
    return res


def f_beta(y, pred, beta=2.0):
    m = prf(y, pred)
    p, r = m["precision"], m["recall"]
    return (1 + beta**2) * p * r / (beta**2 * p + r) if p + r else 0.0


def best_threshold(y, prob):
    """Threshold with the best F2 score (recall-weighted)."""
    scores = [(f_beta(y, (prob >= t).astype(int)), float(round(t, 2))) for t in np.arange(0.05, 0.951, 0.01)]
    return max(scores)


def make_lr(C):
    return LogisticRegression(C=C, max_iter=4000, class_weight="balanced")


# ---------------- main ----------------
def main():
    t0 = time.time()
    text_path = ROOT / "data" / "synthetic.jsonl.gz"
    with open_jsonl(text_path) as f:
        docs = [json.loads(l) for l in f]
    with open_jsonl(ROOT / "data" / "ocr_train.jsonl.gz") as f:
        ocr = [json.loads(l) for l in f]
    ocr_split = {"train": [r for i, r in enumerate(ocr) if i % 7 != 0],
                 "val": [r for i, r in enumerate(ocr) if i % 7 == 0]}            # about 14% held back

    data = {s: build([d for d in docs if d["split"] == s], text_rows) for s in ("train", "test", "heldout")}
    data["ocr_train"] = build(ocr_split["train"], ocr_rows)
    data["ocr_val"] = build(ocr_split["val"], ocr_rows)
    print(f"documents: {len(docs)} text + {len(ocr)} OCR screenshots ({time.time() - t0:.0f}s)")
    print("candidates: " + ", ".join(f"{s}={len(data[s][1])} (private {int(data[s][1].sum())})" for s in data))

    Xt, yt, _ = data["train"]
    Xo, yo, _ = data["ocr_train"]
    X = np.vstack([Xt, Xo])
    y = np.concatenate([yt, yo])
    w = np.concatenate([np.ones(len(yt)), np.full(len(yo), OCR_WEIGHT)])
    is_ocr = np.concatenate([np.zeros(len(yt), bool), np.ones(len(yo), bool)])

    # choose C and threshold by 5-fold CV, scored on the OCR screenshots (what the app really sees)
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=0)
    strata = y * 2 + is_ocr
    cv = {}
    for C in C_GRID:
        oof = np.zeros(len(y))
        for tr, te in skf.split(X, strata):
            m = make_lr(C).fit(X[tr], y[tr], sample_weight=w[tr])
            oof[te] = m.predict_proba(X[te])[:, 1]
        f2, thr = best_threshold(y[is_ocr], oof[is_ocr])
        cv[C] = (f2, thr)
        print(f"  C={C:<5} CV F2 on OCR screenshots = {f2:.4f} at threshold {thr}")
    # scores within 0.002 of the best count as a tie; then take the SIMPLEST model (smallest C = strongest
    # regularisation). Less regularised models memorise template words (e.g. "branch" from one decoy).
    best_f2 = max(v[0] for v in cv.values())
    C_best = min(c for c in cv if cv[c][0] >= best_f2 - 0.002)
    thr = cv[C_best][1]
    print(f"chosen C={C_best} (simplest model within 0.002 of the best CV score), threshold={thr}")

    lr = make_lr(C_best).fit(X, y, sample_weight=w)
    rf = RandomForestClassifier(n_estimators=300, min_samples_leaf=2, class_weight="balanced",
                                random_state=0, n_jobs=-1).fit(X, y, sample_weight=w)

    names = {"test": "text, same styles", "heldout": "text, NEW styles never trained on",
             "ocr_val": "real OCR screenshots, held back"}
    report = {"threshold": thr, "C": C_best, "n_features": len(FEATURE_NAMES),
              "cv_f2_by_C": {str(k): round(v[0], 4) for k, v in cv.items()},
              "training": {"text_documents": sum(d["split"] == "train" for d in docs),
                           "ocr_screenshots": len(ocr_split["train"]),
                           "candidates": int(len(y)), "private_candidates": int(y.sum())}}
    for split in ("test", "heldout", "ocr_val"):
        Xs, ys, meta = data[split]
        rules = np.array([1 if c.rule_valid else 0 for c, _ in meta])
        lr_pred = (lr.predict_proba(Xs)[:, 1] >= thr).astype(int)
        rf_pred = rf.predict(Xs)
        report[split] = {"rules_only": prf(ys, rules), "rules_plus_LR": prf(ys, lr_pred),
                         "rules_plus_RF": prf(ys, rf_pred),
                         "per_category_rules": per_category(ys, rules, meta),
                         "per_category_LR": per_category(ys, lr_pred, meta)}
        print(f"\n== {split.upper()} ({names[split]}) ==")
        print(f"{'model':16}{'precision':>10}{'recall':>8}{'F1':>8}{'FP':>7}{'FN':>7}")
        for k in ("rules_only", "rules_plus_LR", "rules_plus_RF"):
            m = report[split][k]
            print(f"{k:16}{m['precision']:>10.3f}{m['recall']:>8.3f}{m['f1']:>8.3f}{m['fp']:>7}{m['fn']:>7}")
        print(f"  per category   {'rules P/R':>14}   {'LR P/R':>12}")
        for cat in CATEGORIES:
            a, b = report[split]["per_category_rules"][cat], report[split]["per_category_LR"][cat]
            print(f"  {cat:14} {a['precision']:>6.2f}/{a['recall']:<6.2f}   {b['precision']:>6.2f}/{b['recall']:<6.2f}")

    top = sorted(zip(FEATURE_NAMES, lr.coef_[0]), key=lambda t: -abs(t[1]))[:15]
    print("\nTop LR weights:", ", ".join(f"{n}={wt:+.2f}" for n, wt in top))

    model = {
        "type": "logistic_regression", "version": 2, "trained_at": time.strftime("%Y-%m-%d %H:%M"),
        "feature_names": FEATURE_NAMES, "vocab": VOCAB, "categories": CATEGORIES,
        "coef": [round(float(v), 6) for v in lr.coef_[0]], "intercept": round(float(lr.intercept_[0]), 6),
        "threshold": thr,
    }
    (ROOT / "models").mkdir(exist_ok=True)
    (ROOT / "models" / "classifier.json").write_text(json.dumps(model, indent=1), encoding="utf-8")
    (ROOT / "models" / "metrics.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(f"\nsaved models/classifier.json and models/metrics.json ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
