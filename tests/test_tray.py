"""Background (tray) behaviour, run offscreen on a private channel so a real running ShareSafe is untouched.

clean screenshot -> no window; private info -> window + notification; "Hide info & copy image" ->
safe image on the clipboard, window hidden, and that copy is NOT scanned again; paused -> nothing.
"""
import os
import time

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["SHARESAFE_SERVER"] = "ShareSafe-pytest"          # never talk to the user's running copy

from PIL import Image, ImageDraw, ImageFont  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from desktop.app import _png_bytes, qimage_to_pil  # noqa: E402
from desktop.tray import TrayApp  # noqa: E402


def _shot(lines):
    img = Image.new("RGB", (760, 60 + 50 * len(lines)), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype("arial.ttf", 26)
    for i, t in enumerate(lines):
        d.text((20, 25 + 50 * i), t, font=f, fill="black")
    return img


def _put_on_clipboard(img):
    QApplication.clipboard().setImage(QImage.fromData(_png_bytes(img), "PNG"))


def _wait(app, tray):
    for _ in range(600):
        app.processEvents()
        if tray.thread is None or not tray.thread.isRunning():
            break
        time.sleep(0.02)
    app.processEvents()


@pytest.fixture(scope="module")
def setup():
    app = QApplication.instance() or QApplication([])
    tray = TrayApp(app)
    tray.act_auto.blockSignals(True)          # toggling in the test must not change the user's saved setting
    notes = []
    tray.notify = lambda title, msg: notes.append(title)
    yield app, tray, notes
    tray.server.close()


def test_clean_screenshot_shows_nothing(setup):
    app, tray, notes = setup
    _put_on_clipboard(_shot(["Lecture 12 slides are uploaded", "See you in class tomorrow"]))
    tray.check_clipboard()
    _wait(app, tray)
    assert tray.window is None or not tray.window.isVisible()
    assert not notes


def test_private_screenshot_opens_window_and_copy_is_safe(setup):
    app, tray, notes = setup
    _put_on_clipboard(_shot(["Mobile 0300-1234567", "Order # 03451234567"]))
    tray.check_clipboard()
    _wait(app, tray)
    w = tray.window
    assert w is not None and w.isVisible()
    assert notes and "Private info" in notes[-1]
    assert any("Phone number" in f["item"].text() for f in w.findings)

    w.copy_safe()                              # "Hide info & copy image"
    app.processEvents()
    assert not w.isVisible()                   # window goes away after copying
    assert notes[-1] == "Safe image copied"
    from core.ocr import ocr_text
    text = ocr_text(qimage_to_pil(QApplication.clipboard().image())).replace("-", "")
    assert "03001234567" not in text           # the phone number is gone from the clipboard image
    assert "03451234567" in text.replace(" ", "")   # the order id (decoy) is kept

    before = tray.thread
    tray.check_clipboard()                     # our own safe copy must not be scanned again
    assert tray.thread is before


def test_paused_does_nothing(setup):
    app, tray, notes = setup
    tray.act_auto.setChecked(False)
    _put_on_clipboard(_shot(["CNIC 35202-1234567-1"]))
    before = tray.thread
    tray.check_clipboard()
    assert tray.thread is before
    tray.act_auto.setChecked(True)
