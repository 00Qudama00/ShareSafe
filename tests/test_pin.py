"""The review window must not cover other apps after the user clicks somewhere else.

Windows itself is replaced by a fake user32 that records the calls, so this runs offscreen.
"""
import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import desktop.app as appmod  # noqa: E402
from desktop.app import HWND_NOTOPMOST, HWND_TOPMOST, MainWindow  # noqa: E402

OUR, OTHER_APP, CLICKED_APP = 1000, 2000, 3000


class FakeUser32:
    def __init__(self):
        self.calls = []
        self.foreground = OTHER_APP          # the app the user was using when ShareSafe popped up
        self.buttons_down = False

    def SetWindowPos(self, hwnd, after, *rest):
        self.calls.append(("pos", after))
        return 1

    def SetForegroundWindow(self, hwnd):
        return 0                              # Windows refuses (background program)

    def GetForegroundWindow(self):
        return self.foreground

    def GetAsyncKeyState(self, button):
        return -32768 if self.buttons_down and button == 0x01 else 0


@pytest.fixture
def win(monkeypatch):
    QApplication.instance() or QApplication([])
    fake = FakeUser32()
    monkeypatch.setattr(appmod, "_u32", fake)
    w = MainWindow()
    monkeypatch.setattr(w, "_hwnd", lambda: OUR)
    w.resize(600, 400)
    w.move(100, 100)
    w.bring_to_front()
    yield w, fake
    w.hide()


def test_pops_up_pinned_on_top(win):
    w, fake = win
    assert w._pinned and ("pos", HWND_TOPMOST) in fake.calls
    assert w._pin_timer.isActive()


def test_click_outside_sends_it_behind_the_clicked_app(win, monkeypatch):
    w, fake = win
    monkeypatch.setattr(appmod.QCursor, "pos", staticmethod(lambda: QPoint(5, 5)))   # outside the window
    fake.buttons_down = True
    w._watch_outside()
    fake.foreground = CLICKED_APP            # Windows activates the app that was clicked
    w.unpin(clicked_outside=True)            # (normally fired 150 ms later by a timer)
    assert not w._pinned and not w._pin_timer.isActive()
    assert fake.calls[-2:] == [("pos", HWND_NOTOPMOST), ("pos", CLICKED_APP)]   # not on top, below that app


def test_switching_apps_unpins(win):
    w, fake = win
    fake.foreground = CLICKED_APP            # e.g. Alt+Tab or taskbar click
    w._watch_outside()
    assert not w._pinned
    assert fake.calls[-2:] == [("pos", HWND_NOTOPMOST), ("pos", CLICKED_APP)]


def test_click_inside_keeps_it_as_normal_window(win, monkeypatch):
    w, fake = win
    inside = w.frameGeometry().center()
    monkeypatch.setattr(appmod.QCursor, "pos", staticmethod(lambda: inside))
    fake.buttons_down = True
    w._watch_outside()                       # inside click: the timer does nothing ...
    assert w._pinned
    w.unpin()                                # ... the click itself (eventFilter) unpins without pushing it back
    assert fake.calls[-1] == ("pos", HWND_NOTOPMOST)


def test_hiding_unpins(win):
    w, fake = win
    w.hide()
    assert not w._pinned and not w._pin_timer.isActive()
