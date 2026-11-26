"""Review window smoke test (runs the real window offscreen, no tray)."""
import os
import time

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402

from core import redact as R  # noqa: E402
from desktop.app import MainWindow, mask  # noqa: E402


def test_mask():
    assert mask("0300-1234567") == "0300••••••67"
    assert mask("ali.khan@gmail.com") == "al••••••@gmail.com"
    assert "1234" not in mask("482913")


def test_window_scan_and_export(tmp_path, monkeypatch):
    from PIL import Image, ImageDraw, ImageFont
    src = tmp_path / "shot.jpg"
    img = Image.new("RGB", (700, 120), "white")
    ImageDraw.Draw(img).text((20, 40), "Mobile 0300-1234567", font=ImageFont.truetype("arial.ttf", 26), fill="black")
    exif = Image.Exif()
    exif[0x8825] = {1: "N", 2: (31.0, 31.0, 12.0)}
    img.save(src, "JPEG", exif=exif)
    before = R.sha256(src)

    app = QApplication.instance() or QApplication([])
    w = MainWindow()
    w.load_path(src)
    while w.thread.isRunning():
        app.processEvents()
        time.sleep(0.05)
    app.processEvents()
    assert "GPS" in w.meta_label.text()
    assert "private item" in w.banner.text()
    ticked = [f["item"].text() for f in w.findings if f["item"].checkState() == Qt.Checked]
    assert any("Phone number" in t for t in ticked)

    out = tmp_path / "safe.png"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(out), "")))
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))
    w.export()
    assert out.exists() and R.read_metadata(out) == {}
    assert R.sha256(src) == before
