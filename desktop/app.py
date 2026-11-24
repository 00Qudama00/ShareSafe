"""ShareSafe review window (PySide6).

Normally opened by the tray app (desktop/tray.py) when a screenshot or image contains sensitive
information. Shows the image with the risky parts marked, lets the user untick anything that is fine,
and gives one main action: "Hide info & copy image" (puts a redacted, metadata-free copy on the
clipboard). "Save safe copy…" writes a file; the original file is never changed.
"""
from __future__ import annotations

import hashlib
import logging
import io
from pathlib import Path

from PIL import Image, ImageOps
from PySide6.QtCore import QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QBrush, QColor, QCursor, QIcon, QImage, QKeySequence, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QGraphicsScene,
                               QGraphicsView, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMainWindow,
                               QMessageBox, QPushButton, QSplitter, QVBoxLayout, QWidget)

from core import redact as R

RISK_COLOURS = {"high": QColor(220, 38, 38), "medium": QColor(234, 140, 0), "low": QColor(130, 130, 130),
                "manual": QColor(37, 99, 235)}
NAMES = {"PHONE": "Phone number", "EMAIL": "Email address", "CNIC": "CNIC number", "IBAN": "IBAN (bank account)",
         "BANK_ACCOUNT": "Bank account number", "CARD": "Card number", "OTP": "OTP, PIN or CVV code"}
IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.bmp *.webp)"
ICON_PATH = Path(__file__).resolve().parent.parent / "assets" / "sharesafe.ico"

# Win32 calls used to keep the window in front correctly (see MainWindow.pin / unpin).
try:
    import ctypes
    from ctypes import wintypes
    _u32 = ctypes.WinDLL("user32")
    _u32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
    _u32.SetForegroundWindow.argtypes = [wintypes.HWND]
    _u32.GetForegroundWindow.restype = wintypes.HWND
    _u32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    _u32.GetAsyncKeyState.restype = ctypes.c_short
except (OSError, AttributeError):          # not Windows
    _u32 = None
HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
SWP_KEEP = 0x0001 | 0x0002 | 0x0010         # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE


def _png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "PNG")
    return buf.getvalue()


def pil_to_pixmap(img: Image.Image) -> QPixmap:
    pm = QPixmap()
    pm.loadFromData(_png_bytes(img), "PNG")
    return pm


def qimage_to_pil(qimg: QImage) -> Image.Image:
    from PySide6.QtCore import QBuffer, QIODevice
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    qimg.save(buf, "PNG")
    return Image.open(io.BytesIO(bytes(buf.data()))).convert("RGB")


def fingerprint(img: Image.Image) -> str:
    return hashlib.sha256(img.convert("RGB").tobytes()).hexdigest()


def mask(text: str) -> str:
    """Partly hide values in the list so the app itself does not show them in full (shoulder surfing)."""
    if "@" in text:
        local, domain = text.split("@", 1)
        return local[:2] + "•" * max(1, len(local) - 2) + "@" + domain
    keep = 2 if len(text) <= 8 else 4
    return text[:keep] + "•" * max(1, len(text) - keep - 2) + text[-2:]


def load_image_file(path: Path) -> Image.Image:
    with Image.open(path) as im:
        return ImageOps.exif_transpose(im).convert("RGB")      # respect phone rotation


class ScanThread(QThread):
    """OCR + rules + ML off the UI thread. Emits (image, candidates)."""
    done = Signal(object, list)
    failed = Signal(str)

    def __init__(self, img):
        super().__init__()
        self.img = img

    def run(self):
        try:
            from core.pipeline import scan_image          # imported lazily: keeps start-up light
            self.done.emit(self.img, scan_image(self.img))
        except Exception as e:                            # report OCR / model errors instead of crashing
            self.failed.emit(str(e))


class ImageView(QGraphicsView):
    """Shows the image + boxes. In 'draw mode' the user drags to add a manual redaction box."""
    box_drawn = Signal(tuple)

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setBackgroundBrush(QColor(45, 45, 48))
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        # smooth scaling: without this, shrinking a screenshot to fit the window breaks thin text into
        # jagged pixels (only the on-screen preview; the saved / copied image is never scaled)
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.draw_mode = False
        self._start = None
        self._rubber = None

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
            self.scale(f, f)
        else:
            super().wheelEvent(e)

    def set_draw_mode(self, on: bool):
        self.draw_mode = on
        self.setDragMode(QGraphicsView.NoDrag if on else QGraphicsView.ScrollHandDrag)
        self.setCursor(Qt.CrossCursor if on else Qt.ArrowCursor)

    def mousePressEvent(self, e):
        if self.draw_mode and e.button() == Qt.LeftButton:
            self._start = self.mapToScene(e.position().toPoint())
            self._rubber = self.scene().addRect(QRectF(self._start, self._start), QPen(RISK_COLOURS["manual"], 2))
        else:
            super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._rubber is not None:
            self._rubber.setRect(QRectF(self._start, self.mapToScene(e.position().toPoint())).normalized())
        else:
            super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._rubber is not None:
            r = self._rubber.rect()
            self.scene().removeItem(self._rubber)
            self._rubber = None
            if r.width() > 4 and r.height() > 4:
                self.box_drawn.emit((int(r.x()), int(r.y()), int(r.width()), int(r.height())))
        else:
            super().mouseReleaseEvent(e)


BANNER_STYLES = {
    "danger": "background:#fee2e2;color:#991b1b;border:1px solid #fca5a5;",
    "ok": "background:#dcfce7;color:#166534;border:1px solid #86efac;",
    "info": "background:#e0e7ff;color:#1e3a8a;border:1px solid #a5b4fc;",
}


class MainWindow(QMainWindow):
    """The review window. `tray` is the TrayApp when running in the background (None in tests/CLI)."""
    copied_safe = Signal(str)          # fingerprint of an image we put on the clipboard ourselves

    def __init__(self, tray=None):
        super().__init__()
        self.tray = tray
        self.setWindowTitle("ShareSafe")
        if ICON_PATH.exists():
            self.setWindowIcon(QIcon(str(ICON_PATH)))
        self.resize(1250, 780)
        self.setAcceptDrops(True)
        self.img: Image.Image | None = None
        self.src_path: Path | None = None
        self.findings: list[dict] = []
        self.thread = None
        self._pinned = False
        self._pin_fg = None
        self._pin_timer = QTimer(self, interval=50)
        self._pin_timer.timeout.connect(self._watch_outside)

        self.view = ImageView()
        self.view.box_drawn.connect(self.add_manual_box)

        # ---- right panel ----
        self.banner = QLabel()
        self.banner.setWordWrap(True)
        self.banner.setTextFormat(Qt.RichText)
        self.status = self.banner                       # kept name (tests / older code)
        self.meta_label = QLabel("")
        self.meta_label.setWordWrap(True)
        self.meta_label.setStyleSheet("color:#b45309;")

        self.list = QListWidget()
        self.list.setStyleSheet("QListWidget::item{padding:6px;}")
        self.list.itemChanged.connect(self.refresh_boxes)
        self.list.currentItemChanged.connect(self.focus_item)
        self.list_label = QLabel("<b>What ShareSafe found</b> — ticked items will be hidden")

        self.copy_btn = QPushButton("Hide info && copy image")
        self.copy_btn.setToolTip("Puts a safe copy (sensitive parts blacked out, no hidden location data) on the "
                                 "clipboard. Paste it anywhere with Ctrl+V.")
        self.copy_btn.setStyleSheet("QPushButton{background:#1d4ed8;color:white;font-weight:bold;padding:11px;"
                                    "border-radius:6px;font-size:14px;} QPushButton:disabled{background:#93a3c8;}")
        self.copy_btn.clicked.connect(self.copy_safe)
        self.export_btn = QPushButton("Save safe copy…")
        self.export_btn.clicked.connect(self.export)
        self.keep_btn = QPushButton("Keep original")
        self.keep_btn.setToolTip("Close without changing anything.")
        self.keep_btn.clicked.connect(self.close)

        open_btn = QPushButton("Check another image…")
        open_btn.clicked.connect(self.open_dialog)

        # ---- "More options" (advanced, folded away) ----
        self.more_btn = QPushButton("More options ▸")
        self.more_btn.setFlat(True)
        self.more_btn.setStyleSheet("text-align:left;color:#1d4ed8;")
        self.more_btn.clicked.connect(self.toggle_more)
        self.more = QFrame()
        self.draw_btn = QPushButton("Hide another area (draw a box)")
        self.draw_btn.setCheckable(True)
        self.draw_btn.toggled.connect(self.view.set_draw_mode)
        all_btn = QPushButton("Tick all")
        all_btn.clicked.connect(lambda: self.set_all(True))
        none_btn = QPushButton("Untick all")
        none_btn.clicked.connect(lambda: self.set_all(False))
        self.style_box = QComboBox()
        self.style_box.addItems(["solid", "blur", "pixelate"])
        self.style_box.setItemText(0, "solid")
        self.style_box.currentTextChanged.connect(self.style_changed)
        self.style_warn = QLabel("")
        self.style_warn.setWordWrap(True)
        self.style_warn.setStyleSheet("color:#b45309")
        self.preview = QCheckBox("Preview the safe image")
        self.preview.toggled.connect(self.refresh_boxes)
        ml = QVBoxLayout(self.more)
        ml.setContentsMargins(0, 0, 0, 0)
        r1 = QHBoxLayout()
        r1.addWidget(all_btn)
        r1.addWidget(none_btn)
        ml.addLayout(r1)
        ml.addWidget(self.draw_btn)
        r2 = QHBoxLayout()
        r2.addWidget(QLabel("Hide with:"))
        r2.addWidget(self.style_box, 1)
        ml.addLayout(r2)
        ml.addWidget(self.style_warn)
        self.more.setVisible(False)

        side = QVBoxLayout()
        side.addWidget(self.banner)
        side.addWidget(self.meta_label)
        side.addWidget(self.list_label)
        side.addWidget(self.list, 1)
        side.addWidget(self.preview)
        side.addWidget(self.more_btn)
        side.addWidget(self.more)
        side.addWidget(self.copy_btn)
        r3 = QHBoxLayout()
        r3.addWidget(self.export_btn)
        r3.addWidget(self.keep_btn)
        side.addLayout(r3)
        side.addSpacing(6)
        side.addWidget(open_btn)
        note = QLabel("<small>Everything is checked on this computer — nothing is uploaded. ShareSafe can miss "
                      "things, so please have a quick look before sharing.</small>")
        note.setWordWrap(True)
        note.setStyleSheet("color:#6b7280;")
        side.addWidget(note)
        panel = QWidget()
        panel.setLayout(side)
        panel.setMinimumWidth(360)
        panel.setMaximumWidth(460)

        split = QSplitter()
        split.addWidget(self.view)
        split.addWidget(panel)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        split.setSizes([850, 400])
        self.setCentralWidget(split)

        paste_act = QAction(self)
        paste_act.setShortcut(QKeySequence.Paste)
        paste_act.triggered.connect(self.paste)
        self.addAction(paste_act)
        self.show_welcome()

    # ---------------- states ----------------
    def set_banner(self, kind: str, html: str):
        self.banner.setStyleSheet(BANNER_STYLES[kind] + "padding:10px;border-radius:6px;font-size:13px;")
        self.banner.setText(html)

    def set_actions_enabled(self, on: bool):
        for w in (self.copy_btn, self.export_btn, self.draw_btn, self.style_box, self.preview, self.more_btn):
            w.setEnabled(on)

    def show_welcome(self):
        self.img = None
        self.findings.clear()
        self.list.clear()
        self.view.scene().clear()
        self.meta_label.setText("")
        self.set_banner("info", "<b>ShareSafe is protecting your screenshots.</b><br>"
                                "Take a screenshot as usual (Win+Shift+S or PrtScn). If it shows a phone number, "
                                "CNIC, bank or card number, CVV, OTP or email, ShareSafe opens here automatically."
                                "<br><br>To check a saved picture: drag it here, click <i>Check another image…</i>, "
                                "or right-click the picture and choose <i>Check with ShareSafe</i>.")
        self.set_actions_enabled(False)

    # ---- showing the window in front, like a normal app ----
    # Windows does not let a background program take the focus, so when a screenshot with private
    # info arrives, the window is "pinned" on top. The pin is removed by the user's FIRST click:
    #   - click inside ShareSafe  -> it simply becomes a normal window;
    #   - click anywhere else     -> ShareSafe goes behind the app that was clicked (normal behaviour).
    # While pinned, a 50 ms timer watches the mouse buttons / the foreground app; it stops after that.

    def bring_to_front(self):
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()
        if _u32 is not None:
            _u32.SetForegroundWindow(self._hwnd())
        self.pin()
        QApplication.alert(self)

    def _hwnd(self) -> int:
        return int(self.winId())

    def pin(self):
        if _u32 is None or self._pinned:
            return
        _u32.SetWindowPos(self._hwnd(), HWND_TOPMOST, 0, 0, 0, 0, SWP_KEEP)
        self._pinned = True
        self._pin_fg = _u32.GetForegroundWindow()
        QApplication.instance().installEventFilter(self)
        self._pin_timer.start()

    def unpin(self, clicked_outside: bool = False, reason: str = ""):
        if not self._pinned:
            return
        logging.info("window unpinned: %s", reason or ("outside" if clicked_outside else "inside/hidden"))
        self._pinned = False
        self._pin_timer.stop()
        QApplication.instance().removeEventFilter(self)
        hwnd = self._hwnd()
        _u32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_KEEP)
        if clicked_outside:
            fg = _u32.GetForegroundWindow()
            if fg and fg != hwnd:
                _u32.SetWindowPos(hwnd, fg, 0, 0, 0, 0, SWP_KEEP)    # just below the app the user clicked

    def _watch_outside(self):
        """Runs only while pinned: did the user click outside, or switch to another app?"""
        fg = _u32.GetForegroundWindow()
        if fg and fg not in (self._hwnd(), self._pin_fg):          # user switched to another app
            self.unpin(clicked_outside=True, reason=f"foreground changed {self._pin_fg} -> {fg}")
            return
        pressed = any(_u32.GetAsyncKeyState(b) & 0x8000 for b in (0x01, 0x02, 0x04))   # left/right/middle
        if pressed and not self.frameGeometry().contains(QCursor.pos()):
            QTimer.singleShot(150, lambda: self.unpin(clicked_outside=True, reason="mouse click outside"))

    def eventFilter(self, obj, e):
        # a real click / key press inside ShareSafe: keep it in front, but as a normal window
        if e.type() in (e.Type.MouseButtonPress, e.Type.KeyPress) and hasattr(obj, "window") \
                and obj.window() is self:
            QTimer.singleShot(0, self.unpin)
        return False

    def hideEvent(self, e):
        super().hideEvent(e)
        self.unpin()

    def closeEvent(self, e):
        if self.tray is not None:          # running in the tray: closing just hides the window
            e.ignore()
            self.hide()
            self.show_welcome()
        else:
            super().closeEvent(e)

    # ---------------- loading ----------------
    def open_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose a picture to check", "", IMAGE_FILTER)
        if path:
            self.load_path(Path(path))

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() or e.mimeData().hasImage():
            e.acceptProposedAction()

    def dropEvent(self, e):
        md = e.mimeData()
        if md.hasUrls():
            self.load_path(Path(md.urls()[0].toLocalFile()))
        elif md.hasImage():
            self.load_image(qimage_to_pil(md.imageData()), None)

    def paste(self):
        cb = QApplication.clipboard()
        if cb.mimeData().hasImage():
            self.load_image(qimage_to_pil(cb.image()), None)
        elif cb.mimeData().hasUrls():
            self.load_path(Path(cb.mimeData().urls()[0].toLocalFile()))

    def describe_metadata(self, path: Path | None):
        if path is None:
            self.meta_label.setText("")
            return
        meta = R.read_metadata(path)
        if "GPSInfo" in meta:
            self.meta_label.setText("Warning: this picture also contains its GPS location (where it was taken). "
                                    "The safe copy will not include it.")
        elif meta:
            self.meta_label.setText("This picture contains hidden details (camera, date). The safe copy will not.")
        else:
            self.meta_label.setText("")

    def load_path(self, path: Path):
        try:
            img = load_image_file(path)
        except Exception as e:
            QMessageBox.warning(self, "ShareSafe", f"Could not open this picture:\n{e}")
            return
        self.load_image(img, path)

    def load_image(self, img: Image.Image, path: Path | None):
        """Scan an image inside the window (used for Open / drop / paste)."""
        if self.thread is not None and self.thread.isRunning():
            return
        self.show_results(img, None, path)
        self.set_banner("info", "<b>Checking…</b> reading the text in the picture.")
        self.thread = ScanThread(img)
        self.thread.done.connect(lambda im, cands: self.show_results(im, cands, path))
        self.thread.failed.connect(self.scan_failed)
        self.thread.start()

    def scan_failed(self, msg):
        self.set_banner("danger", "<b>Could not check this picture.</b><br>" + msg)
        QMessageBox.critical(self, "ShareSafe", f"Could not check this picture:\n{msg}")

    def show_results(self, img: Image.Image, cands, path: Path | None = None, source: str = "image"):
        """Display an image and (if given) its scan results. cands=None means 'scan in progress'."""
        self.img, self.src_path = img, path
        self.findings.clear()
        self.list.blockSignals(True)
        self.list.clear()
        self.preview.setChecked(False)
        self.describe_metadata(path)
        if cands is None:
            self.list.blockSignals(False)
            self.set_actions_enabled(False)
            self.refresh_boxes()
            self.fit_image()
            return
        for c in sorted(cands, key=lambda c: (not c.sensitive, -(c.score or 0))):
            name = NAMES.get(c.category, c.category)
            label = f"{name}    {mask(c.text)}" + ("" if c.sensitive else "    (probably fine)")
            self._add_finding(c.bbox, label, c.risk, checked=bool(c.sensitive),
                              tip=f"{c.category}, ML score {c.score:.2f}, risk {c.risk}")
        self.list.blockSignals(False)
        n = sum(1 for c in cands if c.sensitive)
        what = "screenshot" if source == "screenshot" else "picture"
        if n:
            self.set_banner("danger", f"<b>Warning: this {what} shows {n} private item{'s' if n != 1 else ''}.</b><br>"
                                      "They are marked in red. Click <b>Hide info &amp; copy image</b> to get a "
                                      "safe copy, then paste it where you want to share it.")
        else:
            self.set_banner("ok", f"<b>Nothing private found in this {what}.</b><br>"
                                  "You can still hide any area with <i>More options</i>.")
        self.set_actions_enabled(True)
        self.list_label.setVisible(bool(cands))
        self.refresh_boxes()
        self.fit_image()

    def toggle_more(self):
        on = not self.more.isVisible()
        self.more.setVisible(on)
        self.more_btn.setText("More options ▾" if on else "More options ▸")

    def fit_image(self):
        """Fit the picture in the window, but never enlarge it beyond its real pixel size.

        On a scaled display (125 % / 150 %) one image pixel = one screen pixel means a scale of 1/dpr,
        so screenshots are shown exactly as sharp as they really are instead of being stretched (blurry).
        """
        if self.img is None:
            return
        vp = self.view.viewport().rect()
        if vp.width() < 10 or vp.height() < 10:
            return
        dpr = self.view.devicePixelRatioF() or 1.0
        s = min((vp.width() - 4) / self.img.width, (vp.height() - 4) / self.img.height, 1.0 / dpr)
        self.view.resetTransform()
        self.view.scale(s, s)
        self.view.centerOn(self.img.width / 2, self.img.height / 2)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fit_image()

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self.fit_image)

    # ---------------- findings ----------------
    def _add_finding(self, box, label, risk, checked, tip=""):
        item = QListWidgetItem(label)
        item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
        item.setCheckState(Qt.Checked if checked else Qt.Unchecked)
        item.setForeground(QBrush(RISK_COLOURS[risk]))
        item.setToolTip(tip)
        self.list.addItem(item)
        self.findings.append({"box": box, "risk": risk, "item": item})

    def add_manual_box(self, box):
        self._add_finding(box, "Area you marked", "manual", True)
        self.list_label.setVisible(True)
        self.refresh_boxes()

    def set_all(self, on):
        for f in self.findings:
            f["item"].setCheckState(Qt.Checked if on else Qt.Unchecked)

    def checked_boxes(self):
        return [f["box"] for f in self.findings if f["item"].checkState() == Qt.Checked]

    def style_changed(self, style):
        high = any(f["risk"] == "high" and f["item"].checkState() == Qt.Checked for f in self.findings)
        self.style_warn.setText("Blur / pixelate can sometimes be undone for short numbers. "
                                "Solid is safest." if style != "solid" and high else "")
        self.refresh_boxes()

    def refresh_boxes(self, *_):
        scene = self.view.scene()
        scene.clear()
        if self.img is None:
            return
        shown = R.redact(self.img, self.checked_boxes(), self.style_box.currentText()) \
            if self.preview.isChecked() else self.img
        scene.addPixmap(pil_to_pixmap(shown)).setTransformationMode(Qt.SmoothTransformation)
        scene.setSceneRect(QRectF(0, 0, self.img.width, self.img.height))
        if self.preview.isChecked():
            return
        for f in self.findings:
            x, y, w, h = f["box"]
            on = f["item"].checkState() == Qt.Checked
            pen = QPen(RISK_COLOURS[f["risk"]], 3 if f["item"] is self.list.currentItem() else 2)
            if not on:
                pen.setStyle(Qt.DashLine)
            fill = QColor(RISK_COLOURS[f["risk"]])
            fill.setAlpha(60 if on else 0)
            f["rect"] = scene.addRect(QRectF(x - 2, y - 2, w + 4, h + 4), pen, QBrush(fill))

    def focus_item(self, cur, _prev):
        self.refresh_boxes()
        for f in self.findings:
            if f["item"] is cur and "rect" in f:
                self.view.centerOn(f["rect"])

    # ---------------- results ----------------
    def safe_image(self) -> Image.Image:
        return R.strip_metadata(R.redact(self.img, self.checked_boxes(), self.style_box.currentText()))

    def copy_safe(self):
        """Put the redacted image on the clipboard (ready to paste into WhatsApp / email)."""
        if self.img is None:
            return
        safe = self.safe_image()
        self.copied_safe.emit(fingerprint(safe))          # the tray must not re-scan our own copy
        QApplication.clipboard().setImage(QImage.fromData(_png_bytes(safe), "PNG"))
        n = len(self.checked_boxes())
        msg = f"Safe copy is ready ({n} area{'s' if n != 1 else ''} hidden). Paste it with Ctrl+V."
        if self.tray is not None:
            self.tray.notify("Safe image copied", msg)
            self.close()
        else:
            self.set_banner("ok", "<b>" + msg + "</b>")

    def export(self):
        if self.img is None:
            return
        start = str(self.src_path.with_name(self.src_path.stem + "_safe.png")) if self.src_path \
            else str(Path.home() / "Pictures" / "safe_screenshot.png")
        out, _ = QFileDialog.getSaveFileName(self, "Save safe copy", start, "PNG (*.png);;JPEG (*.jpg *.jpeg)")
        if not out:
            return
        if self.src_path and Path(out).resolve() == self.src_path.resolve():
            QMessageBox.warning(self, "ShareSafe", "Please choose a different name — ShareSafe never "
                                                   "overwrites your original picture.")
            return
        before = R.sha256(self.src_path) if self.src_path else None
        boxes = self.checked_boxes()
        saved = R.save_clean(R.redact(self.img, boxes, self.style_box.currentText()), out)
        lines = [f"Saved: {saved}", f"Areas hidden: {len(boxes)}",
                 "Hidden details (GPS, camera): " + ("removed" if not R.read_metadata(saved) else "STILL PRESENT")]
        if before:
            same = before == R.sha256(self.src_path)
            lines.append(f"Your original picture: {'unchanged' if same else 'CHANGED'}")
        QMessageBox.information(self, "Safe copy saved", "\n".join(lines))


def main():
    """Open the review window directly (developer use). Normal users start ShareSafe.pyw."""
    import sys
    app = QApplication(sys.argv)
    w = MainWindow()
    w.show()
    if len(sys.argv) > 1:
        w.load_path(Path(sys.argv[1]))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
