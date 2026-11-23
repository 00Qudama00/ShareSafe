"""Command line interface.

    python -m core.cli scan   screenshot.png            # list findings
    python -m core.cli redact screenshot.png -o safe.png --style solid
    python -m core.cli meta   photo.jpg                 # show EXIF / GPS
"""
import argparse
import sys

from PIL import Image

from . import redact as R
from .pipeline import scan_image


def main(argv=None):
    ap = argparse.ArgumentParser(prog="sharesafe")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("image")
    s.add_argument("--rules-only", action="store_true")
    r = sub.add_parser("redact")
    r.add_argument("image")
    r.add_argument("-o", "--out", required=True)
    r.add_argument("--style", choices=R.STYLES, default="solid")
    r.add_argument("--rules-only", action="store_true")
    m = sub.add_parser("meta")
    m.add_argument("image")
    a = ap.parse_args(argv)

    if a.cmd == "meta":
        meta = R.read_metadata(a.image)
        print(meta if meta else "no metadata")
        return

    img = Image.open(a.image)
    cands = scan_image(img, use_ml=not a.rules_only)
    for c in cands:
        mark = "FLAG" if c.sensitive else "skip"
        score = f"{c.score:.2f}" if c.score is not None else "  - "
        print(f"[{mark}] {c.category:13} risk={c.risk:6} score={score}  {c.text!r}  box={c.bbox}")
    if a.cmd == "redact":
        from pathlib import Path
        if Path(a.out).resolve() == Path(a.image).resolve():
            sys.exit("refusing to overwrite the original; choose another -o path")
        before = R.sha256(a.image)
        boxes = [c.bbox for c in cands if c.sensitive]
        out = R.save_clean(R.redact(img, boxes, a.style), a.out)
        print(f"redacted {len(boxes)} item(s) -> {out}")
        print("original unchanged:", before == R.sha256(a.image))


if __name__ == "__main__":
    main()
