"""Image-level tests: OCR fixes, redaction, metadata removal, original preserved, end-to-end scan."""
import shutil

import pytest
from PIL import Image, ImageDraw, ImageFont

from core import redact as R
from core.ocr import fix_digits


def test_fix_digits():
    assert fix_digits("Q@312-7196683") == "00312-7196683"
    assert fix_digits("34871-7748364-@") == "34871-7748364-0"
    assert fix_digits("ali@gmail.com") == "ali@gmail.com"          # emails untouched
    assert fix_digits("PK26HABB7207547354864390") == "PK26HABB7207547354864390"  # IBAN bank code kept
    assert fix_digits("Order") == "Order"


def _img(size=(200, 60)):
    img = Image.new("RGB", size, "white")
    ImageDraw.Draw(img).text((10, 20), "0300-1234567", fill="black")
    return img


@pytest.mark.parametrize("style", R.STYLES)
def test_redact_changes_only_box(style):
    img = _img()
    out = R.redact(img, [(10, 15, 100, 20)], style, pad=0)
    assert out.size == img.size
    assert out.getpixel((150, 50)) == img.getpixel((150, 50))      # outside box untouched
    assert out.crop((10, 15, 110, 35)).tobytes() != img.crop((10, 15, 110, 35)).tobytes()


def test_solid_is_single_colour():
    out = R.redact(_img(), [(10, 15, 100, 20)], "solid", pad=0)
    assert len(out.crop((10, 15, 110, 35)).getcolors()) == 1


def test_export_strips_exif_and_keeps_original(tmp_path):
    src = tmp_path / "photo.jpg"
    exif = Image.Exif()
    exif[0x010F] = "DemoPhone"
    exif[0x8825] = {1: "N", 2: (31.0, 31.0, 12.0)}
    _img().save(src, "JPEG", exif=exif)
    assert "GPSInfo" in R.read_metadata(src)
    before = R.sha256(src)
    out = R.save_clean(R.redact(Image.open(src), [(10, 15, 100, 20)]), tmp_path / "safe.jpg")
    assert R.read_metadata(out) == {}
    assert R.sha256(src) == before


@pytest.mark.skipif(not (shutil.which("tesseract") or
                         __import__("os").path.exists(r"C:\Program Files\Tesseract-OCR\tesseract.exe")),
                    reason="Tesseract not installed")
def test_end_to_end_scan_and_redact():
    from core.ocr import ocr_text
    from core.pipeline import scan_image
    img = Image.new("RGB", (700, 160), "white")
    f = ImageFont.truetype("arial.ttf", 24)
    d = ImageDraw.Draw(img)
    d.text((20, 20), "Mobile 0300-1234567", font=f, fill="black")
    d.text((20, 70), "Order # 03451234567", font=f, fill="black")
    found = {c.text: c.sensitive for c in scan_image(img)}
    assert found.get("0300-1234567") is True
    assert found.get("03451234567") is False
    boxes = [c.bbox for c in scan_image(img) if c.sensitive]
    assert "03001234567" not in ocr_text(R.redact(img, boxes)).replace("-", "")
