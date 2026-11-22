"""Redaction + safe export.

- solid    : pixels replaced with a flat colour (irreversible, default for high risk)
- blur     : strong Gaussian blur   (weaker: short digit strings can sometimes be guessed)
- pixelate : mosaic                 (weaker, same reason)

Export rebuilds the image from raw pixels only, so EXIF / GPS / text chunks are dropped.
The original file is only ever read, never written.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from PIL import ExifTags, Image, ImageDraw, ImageFilter

STYLES = ("solid", "blur", "pixelate")


def _padded(box, pad, size):
    x, y, w, h = box
    return (max(0, x - pad), max(0, y - pad), min(size[0], x + w + pad), min(size[1], y + h + pad))


def redact(img: Image.Image, boxes, style: str = "solid", pad: int = 3, color=(0, 0, 0)) -> Image.Image:
    """Return a NEW image with every (x, y, w, h) box redacted."""
    if style not in STYLES:
        raise ValueError(f"style must be one of {STYLES}")
    out = img.convert("RGB").copy()
    draw = ImageDraw.Draw(out)
    for box in boxes:
        x0, y0, x1, y1 = _padded(box, pad, out.size)
        if x1 <= x0 or y1 <= y0:
            continue
        if style == "solid":
            draw.rectangle([x0, y0, x1 - 1, y1 - 1], fill=color)
        elif style == "blur":
            region = out.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(radius=max(6, (y1 - y0) // 2)))
            out.paste(region, (x0, y0))
        else:  # pixelate
            region = out.crop((x0, y0, x1, y1))
            block = max(6, (y1 - y0) // 2)
            small = region.resize((max(1, region.width // block), max(1, region.height // block)), Image.BILINEAR)
            out.paste(small.resize(region.size, Image.NEAREST), (x0, y0))
    return out


def strip_metadata(img: Image.Image) -> Image.Image:
    """Copy only the pixels into a fresh image (no EXIF, GPS, ICC, PNG text)."""
    rgb = img.convert("RGB")
    return Image.frombytes("RGB", rgb.size, rgb.tobytes())     # raw pixels only, nothing else copied


def save_clean(img: Image.Image, path: str | Path) -> Path:
    path = Path(path)
    clean = strip_metadata(img)
    if path.suffix.lower() in (".jpg", ".jpeg"):
        # no exif= argument -> none written. quality 95 + no chroma subsampling keeps small text sharp
        clean.save(path, "JPEG", quality=95, subsampling=0)
    else:
        path = path.with_suffix(".png")
        clean.save(path, "PNG")
    return path


def read_metadata(path: str | Path) -> dict:
    """Human-readable EXIF summary (to show 'before vs after' in the app and the report)."""
    with Image.open(path) as im:
        exif = im.getexif()
        out = {ExifTags.TAGS.get(k, str(k)): str(v)[:60] for k, v in exif.items()}
        gps = exif.get_ifd(0x8825)
        if gps:
            out["GPSInfo"] = {ExifTags.GPSTAGS.get(k, str(k)): str(v) for k, v in gps.items()}
        out.update({f"png:{k}": str(v)[:60] for k, v in im.info.items() if isinstance(v, str)})
    return out


def sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()
