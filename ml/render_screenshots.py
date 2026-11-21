"""Render fictional documents to PNG/JPEG "screenshots" with ground truth, for OCR training and evaluation.

    python -m ml.render_screenshots --n 1000 --seed 4242 --out data/eval_large --hard 0.5

Half of the images use training styles and half use held-out styles (unless --styles is given).
--hard is the share of images made harder (small text 12-15 px, JPEG compression, slight blur,
downscaling), like screenshots that were resized or sent through a chat app.
Output: <out>/img_XXXX.png|jpg and <out>/ground_truth.json
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from ml.generate_dataset import Gen

FONTS = ["arial.ttf", "segoeui.ttf", "calibri.ttf", "tahoma.ttf", "consola.ttf", "verdana.ttf", "times.ttf",
         "georgia.ttf", "trebuc.ttf", "cour.ttf"]
THEMES = {
    "light": {"bg": (255, 255, 255), "fg": (20, 20, 20)},
    "dark": {"bg": (17, 27, 33), "fg": (233, 237, 239)},
    "paper": {"bg": (240, 242, 245), "fg": (40, 40, 60)},
    "blue": {"bg": (232, 240, 254), "fg": (32, 33, 36)},
    "chat": {"bg": (236, 229, 221), "fg": (17, 27, 33), "bubble": (255, 255, 255)},
}
TWO_COLUMN_STYLES = {"receipt", "portal", "courier", "profile", "bank_app", "wallet", "utility_bill", "form",
                     "card_screen", "payout", "flight", "hospital", "classified"}


def font(name, size):
    try:
        return ImageFont.truetype(name, size)
    except OSError:
        return ImageFont.truetype("arial.ttf", size)


def render(doc, rnd: random.Random, hard: bool = False):
    """Draw one document. Returns (PIL image, info dict, jpeg_quality or None)."""
    fname = rnd.choice(FONTS)
    size = rnd.randint(12, 15) if hard and rnd.random() < 0.6 else rnd.randint(16, 28)
    f = font(fname, size)
    theme_name = rnd.choice(list(THEMES))
    th = THEMES[theme_name]
    line_h = int(size * rnd.uniform(1.6, 2.1))
    two_col = doc["style"] in TWO_COLUMN_STYLES and rnd.random() < 0.6
    # lines drawn as "label | value": the value column starts after the longest label (no overlap)
    split_at = {}
    for li, line in enumerate(doc["lines"]):
        spans = [s for s in doc["spans"] if s[0] == li]
        if two_col and spans and spans[0][1] > 0:
            split_at[li] = spans[0][1]
    longest_label = max((f.getlength(doc["lines"][li][:c].strip()) for li, c in split_at.items()), default=0)
    col2 = int(max(rnd.randint(300, 420), 30 + longest_label + 3 * size))
    longest = max((f.getlength(doc["lines"][li][split_at[li]:] if li in split_at else l)
                   + (col2 if li in split_at else 30) for li, l in enumerate(doc["lines"])), default=100)
    width = int(max(700, longest + 50))
    img = Image.new("RGB", (width, 40 + line_h * len(doc["lines"])), th["bg"])
    d = ImageDraw.Draw(img)
    for li, line in enumerate(doc["lines"]):
        y = 20 + li * line_h
        if "bubble" in th and line and li not in split_at:
            w = f.getlength(line)
            d.rounded_rectangle([22, y - 4, 38 + w, y + size + 6], radius=8, fill=th["bubble"])
        if li in split_at:
            cut = split_at[li]
            d.text((30, y), line[:cut].strip(), font=f, fill=th["fg"])
            d.text((col2, y), line[cut:], font=f, fill=th["fg"])
        else:
            d.text((30, y), line, font=f, fill=th["fg"])
    quality = None
    if hard:
        if rnd.random() < 0.35:                                   # slightly soft (resized / photographed)
            img = img.filter(ImageFilter.GaussianBlur(rnd.uniform(0.3, 0.7)))
        if rnd.random() < 0.35:                                   # downscaled by a chat app
            s = rnd.uniform(0.7, 0.9)
            img = img.resize((int(img.width * s), int(img.height * s)), Image.LANCZOS)
        if rnd.random() < 0.5:
            quality = rnd.randint(55, 85)
    info = {"font": fname, "size": size, "theme": theme_name, "two_column": two_col, "hard": hard,
            "jpeg_quality": quality}
    return img, info, quality


def fake_exif():
    """Fictional camera + GPS tags (to show they are removed on export)."""
    exif = Image.Exif()
    exif[0x010F] = "DemoPhone"
    exif[0x0110] = "Model X1"
    exif[0x0132] = "2026:11:20 14:31:07"
    exif[0x8825] = {1: "N", 2: (31.0, 31.0, 12.0), 3: "E", 4: (74.0, 21.0, 30.0)}
    return exif


def make_docs(n: int, seed: int, styles: str = "mixed", hard_share: float = 0.0):
    """Yield (doc_json, rnd, hard, split) for n documents (shared with ml/build_ocr_training.py)."""
    g, rnd = Gen(seed, ocr_noise=0.0), random.Random(seed)   # no fake OCR noise: real OCR adds its own
    for i in range(n):
        if styles == "train":
            pool, split = Gen.TRAIN_STYLES, "seen_style"
        elif styles == "heldout":
            pool, split = Gen.HELDOUT_STYLES, "heldout_style"
        else:
            pool, split = (Gen.TRAIN_STYLES, "seen_style") if i % 2 == 0 else (Gen.HELDOUT_STYLES, "heldout_style")
        doc = g.make(rnd.choice(pool)).to_json()
        yield doc, rnd, rnd.random() < hard_share, split


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--out", default="data/eval_images")
    ap.add_argument("--hard", type=float, default=0.0, help="share of harder images (0 to 1)")
    ap.add_argument("--styles", choices=["mixed", "train", "heldout"], default="mixed")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    gt = []
    for i, (doc, rnd, hard, split) in enumerate(make_docs(a.n, a.seed, a.styles, a.hard)):
        img, info, quality = render(doc, rnd, hard)
        with_exif = i % 10 == 9
        is_jpg = with_exif or quality is not None
        name = f"img_{i:04d}." + ("jpg" if is_jpg else "png")
        if is_jpg:
            kw = {"exif": fake_exif()} if with_exif else {}
            img.save(out / name, "JPEG", quality=quality or 95, **kw)
        else:
            img.save(out / name, "PNG")
        items = [{"line": s[0], "value": doc["lines"][s[0]][s[1]:s[2]], "category": s[3], "sensitive": s[4]}
                 for s in doc["spans"]]
        gt.append({"file": name, "style": doc["style"], "split": split, "has_exif": with_exif, **info,
                   "lines": doc["lines"], "items": items})
    (out / "ground_truth.json").write_text(json.dumps(gt, indent=1), encoding="utf-8")
    print(f"rendered {a.n} images -> {out}")


if __name__ == "__main__":
    main()
