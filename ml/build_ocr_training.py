"""Make realistic training data: render screenshots, read them with real Tesseract OCR, save the OCR words.

    python -m ml.build_ocr_training            (defaults: 3,000 screenshots, about 6 minutes on 6 cores)

Why: text-only training data has no OCR mistakes, but real screenshots do (split IBANs, dropped or
misread digits, merged words). Training on real OCR output teaches the model to handle them.
Only TRAINING styles are used; held-out styles stay unseen. A different seed from the test sets.
Output: data/ocr_train.jsonl.gz, one line per screenshot:
    {"style", "hard", "w", "h", "words": [[text, x, y, w, h, line], ...], "items": [{value, category, sensitive}]}
"""
from __future__ import annotations

import argparse
import io
import json
import time
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

from core.ocr import ocr_words
from ml.generate_dataset import open_jsonl
from ml.render_screenshots import make_docs, render


def ocr_record(doc, img, hard):
    words = ocr_words(img)
    items = [{"value": doc["lines"][s[0]][s[1]:s[2]], "category": s[3], "sensitive": s[4]} for s in doc["spans"]]
    return {"style": doc["style"], "hard": hard, "w": img.width, "h": img.height,
            "words": [[w.text, w.x, w.y, w.w, w.h, w.line] for w in words], "items": items}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=3000)
    ap.add_argument("--seed", type=int, default=1717)
    ap.add_argument("--hard", type=float, default=0.5)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--out", default="data/ocr_train.jsonl.gz")
    a = ap.parse_args()
    t0, done = time.time(), 0
    batch = []
    with open_jsonl(a.out, "wt") as f, ThreadPoolExecutor(max_workers=a.workers) as ex:
        def flush():
            nonlocal batch, done
            for rec in ex.map(lambda b: ocr_record(*b), batch):
                f.write(json.dumps(rec) + "\n")
            done += len(batch)
            batch = []
            print(f"  {done}/{a.n} screenshots read ({time.time() - t0:.0f}s)", flush=True)
        for doc, rnd, hard, _split in make_docs(a.n, a.seed, "train", a.hard):
            img, _info, quality = render(doc, rnd, hard)
            if quality is not None:                       # real JPEG artefacts, like a shared screenshot
                buf = io.BytesIO()
                img.save(buf, "JPEG", quality=quality)
                img = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
            batch.append((doc, img, hard))
            if len(batch) == 120:
                flush()
        if batch:
            flush()
    print(f"wrote {done} OCR records -> {a.out} in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
