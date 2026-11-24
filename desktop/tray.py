"""ShareSafe background app: lives in the Windows system tray (icons next to the clock).

What it does, with no user action needed:
  - every new picture on the clipboard (Win+Shift+S, PrtScn, Alt+PrtScn, "Copy image") is checked
    in the background;
  - clean  -> nothing happens (no window, no sound);
  - private info found -> the review window opens by itself + a Windows notification.
Also: right-click a picture > "Check with ShareSafe", or the Start Menu / Desktop shortcut.

Resource use: idle = only the Qt event loop waiting for a clipboard signal (≈0 % CPU). The OCR model
code is imported only when the first picture is checked, and the review window only when needed.
Only one ShareSafe runs per user: a second start hands its files to the running one (QLocalServer).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtGui import QAction, QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from desktop import winintegration as W
from desktop.app import ICON_PATH, MainWindow, ScanThread, fingerprint, qimage_to_pil

SERVER_NAME = os.environ.get("SHARESAFE_SERVER") or "ShareSafe-" + os.environ.get("USERNAME", "user")
MIN_PIXELS = 120 * 40          # ignore tiny clipboard images (icons, emoji)


def send_to_running(msg: dict) -> bool:
    """If ShareSafe is already running, give it `msg` and return True."""
    sock = QLocalSocket()
    sock.connectToServer(SERVER_NAME)
    if not sock.waitForConnected(500):
        return False
    try:   # we were started by the user, so we may give the running ShareSafe the right to come to the front
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)        # ASFW_ANY
    except Exception:
        pass
    sock.write(json.dumps(msg).encode("utf-8"))
    sock.flush()
    sock.waitForBytesWritten(1000)
    sock.disconnectFromServer()
    return True


class TrayApp:
    def __init__(self, app: QApplication, welcome: bool = False):
        self.app = app
        self.settings = QSettings("ShareSafe", "ShareSafe")
        self.window: MainWindow | None = None
        self.thread: ScanThread | None = None
        self.pending = None                      # newest snip that arrived while a scan was running
        self.recent: list[str] = []              # fingerprints already handled (incl. our own safe copies)
        self.errors_shown = False

        W.ensure_icon()
        self.icon = QIcon(str(ICON_PATH))
        self.tray = QSystemTrayIcon(self.icon)
        self.tray.setToolTip("ShareSafe — checking your screenshots")
        menu = QMenu()
        act_open = QAction("Open ShareSafe", menu)
        act_open.triggered.connect(self.open_window)
        act_check = QAction("Check a picture…", menu)
        act_check.triggered.connect(self.check_picture)
        self.act_auto = QAction("Check screenshots automatically", menu, checkable=True)
        self.act_auto.setChecked(self.settings.value("auto_scan", True, type=bool))
        self.act_auto.toggled.connect(self.set_auto)
        self.act_startup = QAction("Start with Windows", menu, checkable=True)
        self.act_startup.setChecked(W.startup_enabled())
        self.act_startup.toggled.connect(W.set_startup)
        act_quit = QAction("Quit ShareSafe", menu)
        act_quit.triggered.connect(self.quit)
        for a in (act_open, act_check, None, self.act_auto, self.act_startup, None, act_quit):
            menu.addSeparator() if a is None else menu.addAction(a)
        self.menu = menu                         # keep a reference (Qt would delete it otherwise)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._activated)
        self.tray.messageClicked.connect(self.open_window)
        self.tray.show()

        # single instance: other starts send us their files
        QLocalServer.removeServer(SERVER_NAME)
        self.server = QLocalServer()
        self.server.newConnection.connect(self._new_connection)
        self.server.listen(SERVER_NAME)

        # clipboard watcher (Snipping Tool sets several formats in a row -> wait a moment)
        self.clip_timer = QTimer(singleShot=True, interval=400)
        self.clip_timer.timeout.connect(self.check_clipboard)
        QApplication.clipboard().dataChanged.connect(self.clip_timer.start)

        if welcome or not self.settings.value("welcomed", False, type=bool):
            self.notify("ShareSafe is now running",
                        "It checks your screenshots automatically and only appears if one shows private "
                        "information. You can find it here, next to the clock.")
            self.settings.setValue("welcomed", True)

    # ---------------- helpers ----------------
    def notify(self, title: str, msg: str):
        self.tray.showMessage(title, msg, self.icon, 7000)

    def win(self) -> MainWindow:
        if self.window is None:
            self.window = MainWindow(tray=self)
            self.window.copied_safe.connect(self.remember)
        return self.window

    def remember(self, fp: str):
        self.recent.append(fp)
        del self.recent[:-20]

    def busy(self) -> bool:
        return self.thread is not None and self.thread.isRunning()

    def _activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.open_window()

    def set_auto(self, on: bool):
        self.settings.setValue("auto_scan", on)
        self.tray.setToolTip("ShareSafe — checking your screenshots" if on
                             else "ShareSafe — paused (not checking screenshots)")

    # ---------------- windows / files ----------------
    def open_window(self):
        self.win().bring_to_front()

    def check_picture(self):
        w = self.win()
        w.bring_to_front()
        w.open_dialog()

    def open_files(self, files: list[str]):
        w = self.win()
        w.bring_to_front()
        for f in files[:1]:                      # one picture at a time
            w.load_path(Path(f))

    def _new_connection(self):
        sock = self.server.nextPendingConnection()
        sock.readyRead.connect(lambda s=sock: self._read(s))

    def _read(self, sock):
        try:
            msg = json.loads(bytes(sock.readAll()).decode("utf-8") or "{}")
        except ValueError:
            return
        if msg.get("quit"):
            self.quit()
        elif msg.get("files"):
            self.open_files(msg["files"])
        elif msg.get("show"):
            self.open_window()

    # ---------------- automatic screenshot check ----------------
    def check_clipboard(self):
        if not self.act_auto.isChecked():
            return
        cb = QApplication.clipboard()
        md = cb.mimeData()
        if md is None or not md.hasImage():
            return
        qimg = cb.image()
        if qimg.isNull() or qimg.width() * qimg.height() < MIN_PIXELS:
            return
        img = qimage_to_pil(qimg)
        fp = fingerprint(img)
        if fp in self.recent:
            return
        self.remember(fp)
        if self.busy():
            self.pending = img
            return
        self.scan(img)

    def scan(self, img):
        self.tray.setToolTip("ShareSafe — checking a screenshot…")
        self.thread = ScanThread(img)
        self.thread.done.connect(self.scan_done)
        self.thread.failed.connect(self.scan_failed)
        self.thread.start()

    def scan_done(self, img, cands):
        n = sum(1 for c in cands if c.sensitive)
        if n:
            w = self.win()
            w.show_results(img, cands, None, source="screenshot")
            w.bring_to_front()
            self.notify("Private info in your screenshot",
                        f"{n} item{'s' if n != 1 else ''} found. Click here to hide "
                        f"{'them' if n != 1 else 'it'} before sharing.")
            self.tray.setToolTip(f"ShareSafe — last screenshot had {n} private item(s)")
        else:
            self.tray.setToolTip("ShareSafe — last screenshot was fine")
        self._next()

    def scan_failed(self, msg):
        if not self.errors_shown:                # do not nag on every screenshot
            self.notify("ShareSafe could not check a screenshot", msg[:200])
            self.errors_shown = True
        self.tray.setToolTip("ShareSafe — last check failed")
        self._next()

    def _next(self):
        if self.pending is not None:
            img, self.pending = self.pending, None
            self.scan(img)

    def quit(self):
        self.tray.hide()
        self.server.close()
        self.app.quit()


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)

    if "--uninstall" in args:
        QApplication(sys.argv[:1])
        send_to_running({"quit": True})          # stop the running copy first
        W.uninstall()
        print("ShareSafe was removed: start-up entry, right-click menu and shortcuts deleted.")
        return 0

    if "--install" in args:
        import subprocess
        W.install()
        print("ShareSafe set up: Start Menu + Desktop shortcuts, right-click 'Check with ShareSafe', "
              "starts with Windows.")
        # start the background app as its own process (the installer window can then close)
        subprocess.Popen([W.pythonw(), str(W.ENTRY), "--background", "--welcome"], cwd=str(W.ROOT),
                         creationflags=0x00000008 | 0x00000200)      # DETACHED_PROCESS | NEW_PROCESS_GROUP
        return 0

    files = [a for a in args if not a.startswith("--")]
    background = "--background" in args
    installing = "--welcome" in args
    app = QApplication(sys.argv[:1])
    app.setApplicationName("ShareSafe")
    app.setQuitOnLastWindowClosed(False)
    if send_to_running({"files": files, "show": not background}):
        return 0                                 # already running: it takes over
    if not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.warning(None, "ShareSafe", "The Windows system tray is not available.")
    tray = TrayApp(app, welcome=installing)
    if files:
        tray.open_files(files)
    elif not background:
        tray.open_window()
    return app.exec()
