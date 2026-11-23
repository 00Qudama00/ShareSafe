"""End-to-end evaluation on rendered screenshots (real Tesseract OCR, not synthetic text).

    python -m ml.render_screenshots
    python -m ml.evaluate_images

Measures, per image set (seen styles / held-out styles):
 1. detection: precision / recall / false positives, rules-only vs rules + ML, per category
 2. redaction strength: re-OCR the exported image for each style (solid / blur / pixelate)
    and count sensitive values that can still be read
 3. solid boxes really contain one colour only
 4. original file unchanged (SHA-256 before == after)
 5. EXIF / GPS removed from the export
 6. scan time per image
Writes models/image_eval.json
"""
from __future__ import annotations

import json
import re
import tempfile
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

from core import redact as R
from core.classifier import SensitivityModel
from core.detector import CATEGORIES, detect
from core.ocr import ocr_text, ocr_words
from ml.matching import same, still_readable

ROOT = Path(__file__).resolve().parent.parent
MODEL = SensitivityModel()


def evaluate_one(entry, folder: Path, redaction: bool = True):
    path = folder / entry["file"]
    before_hash = R.sha256(path)
    img = Image.open(path)
    t0 = time.perf_counter()
    words = ocr_words(img)
    cands = MODEL.apply(detect(words), img.width, img.height)
    scan_s = time.perf_counter() - t0

    sens = [it for it in entry["items"] if it["sensitive"]]
    res = {"file": entry["file"], "split": entry["split"], "hard": entry.get("hard", False),
           "style": entry.get("style"), "scan_s": scan_s, "modes": {}}
    for mode in ("rules", "ml"):
        flagged = [c for c in cands if (c.rule_valid if mode == "rules" else c.sensitive)]
        tp_items = [it for it in sens if any(same(c.text, it["value"]) for c in flagged)]
        fn_items = [it for it in sens if it not in tp_items]
        fp = [c for c in flagged if not any(same(c.text, it["value"]) for it in sens)]
        res["modes"][mode] = {
            "tp": [it["category"] for it in tp_items], "fn": [it["category"] for it in fn_items],
            "fp": [c.category for c in fp], "fn_values": [it["value"] for it in fn_items],
            "fp_values": [c.text for c in fp]}

    if not redaction:                              # detection-only run (large test sets)
        return res

    # redaction strength (ML-flagged boxes, all three styles)
    boxes = [c.bbox for c in cands if c.sensitive]
    caught = [it for it in sens if any(same(c.text, it["value"]) for c in cands if c.sensitive)]
    res["leaks"], res["solid_single_colour"] = {}, True
    with tempfile.TemporaryDirectory() as td:
        for style in R.STYLES:
            red = R.redact(img, boxes, style)
            if style == "solid":
                for b in boxes:
                    x0, y0 = max(0, b[0]), max(0, b[1])
                    region = red.crop((x0, y0, x0 + b[2], y0 + b[3]))
                    if len(region.getcolors(1 << 16) or [0, 0]) != 1:
                        res["solid_single_colour"] = False
            out = R.save_clean(red, Path(td) / ("out" + path.suffix))
            text = ocr_text(Image.open(out))
            res["leaks"][style] = [it["value"] for it in caught if still_readable(it["value"], text)]
            if style == "solid":
                res["exif_removed"] = not R.read_metadata(out)
    res["n_caught"] = len(caught)
    res["original_unchanged"] = before_hash == R.sha256(path)
    return res


def summarize(results, split):
    if split in ("hard", "normal"):
        rs = [r for r in results if r.get("hard", False) == (split == "hard")]
    else:
        rs = [r for r in results if r["split"] == split or split == "all"]
    out = {"images": len(rs)}
    for mode in ("rules", "ml"):
        tp = sum(len(r["modes"][mode]["tp"]) for r in rs)
        fn = sum(len(r["modes"][mode]["fn"]) for r in rs)
        fp = sum(len(r["modes"][mode]["fp"]) for r in rs)
        p = tp / (tp + fp) if tp + fp else 0
        rc = tp / (tp + fn) if tp + fn else 0
        cat = defaultdict(lambda: [0, 0, 0])
        for r in rs:
            for k, i in (("tp", 0), ("fn", 1), ("fp", 2)):
                for c in r["modes"][mode][k]:
                    cat[c][i] += 1
        out[mode] = {"precision": round(p, 3), "recall": round(rc, 3), "tp": tp, "fn": fn, "fp": fp,
                     "per_category": {c: dict(zip(("tp", "fn", "fp"), cat[c])) for c in CATEGORIES}}
    return out


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--folder", default="data/eval_images", help="folder with images + ground_truth.json")
    ap.add_argument("--out", default="models/image_eval.json")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--no-redaction", action="store_true", help="only measure detection (faster)")
    args = ap.parse_args()
    folder = ROOT / args.folder
    gt = json.loads((folder / "ground_truth.json").read_text(encoding="utf-8"))
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        results = list(ex.map(lambda e: evaluate_one(e, folder, not args.no_redaction), gt))
    print(f"evaluated {len(results)} images in {time.time() - t0:.0f}s\n")

    splits = ["seen_style", "heldout_style", "all"]
    if any(r.get("hard") for r in results):
        splits = ["seen_style", "heldout_style", "normal", "hard", "all"]
    report = {s: summarize(results, s) for s in splits}
    for s in splits:
        r = report[s]
        print(f"== {s} ({r['images']} images) ==")
        for mode, name in (("rules", "rules only"), ("ml", "rules + LR")):
            m = r[mode]
            print(f"  {name:11} precision {m['precision']:.3f}  recall {m['recall']:.3f}  "
                  f"(TP {m['tp']}, FN {m['fn']}, FP {m['fp']})")
    print("\nper category (all images)   rules TP/FN/FP     LR TP/FN/FP")
    for c in CATEGORIES:
        a, b = report["all"]["rules"]["per_category"][c], report["all"]["ml"]["per_category"][c]
        print(f"  {c:14} {a['tp']:>9}/{a['fn']}/{a['fp']:<8} {b['tp']:>8}/{b['fn']}/{b['fp']}")

    if not args.no_redaction:
        caught = sum(r["n_caught"] for r in results)
        leaks = {s: sum(len(r["leaks"][s]) for r in results) for s in R.STYLES}
        report["redaction"] = {"values_redacted": caught, "readable_after_reocr": leaks,
                               "solid_boxes_single_colour": all(r["solid_single_colour"] for r in results),
                               "originals_unchanged": all(r["original_unchanged"] for r in results),
                               "exif_removed_all": all(r["exif_removed"] for r in results)}
        print(f"\nredaction: {caught} values redacted; still readable after re-OCR: {leaks}")
        print("solid boxes single colour:", report["redaction"]["solid_boxes_single_colour"],
              "| originals unchanged:", report["redaction"]["originals_unchanged"],
              "| EXIF removed:", report["redaction"]["exif_removed_all"])
    times = sorted(r["scan_s"] for r in results)
    report["scan_seconds"] = {"mean": round(sum(times) / len(times), 2), "median": round(times[len(times) // 2], 2),
                              "max": round(times[-1], 2)}
    print("scan time per image (s):", report["scan_seconds"])

    misses = [(r["file"], v) for r in results for v in r["modes"]["ml"]["fn_values"]]
    fps = [(r["file"], v) for r in results for v in r["modes"]["ml"]["fp_values"]]
    print(f"\nLR misses ({len(misses)}):", misses[:15])
    print(f"LR false positives ({len(fps)}):", fps[:15])
    report["examples"] = {"ml_misses": misses, "ml_false_positives": fps}
    (ROOT / args.out).write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(f"\nsaved {args.out}")


if __name__ == "__main__":
    main()
