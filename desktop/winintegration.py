"""Windows integration for ShareSafe (current user only, no admin rights, fully removable).

  - Start with Windows : HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run  ->  "ShareSafe"
  - Right-click menu   : HKCU\\Software\\Classes\\SystemFileAssociations\\image\\shell\\ShareSafe
                         ("Check with ShareSafe" on every image file)
  - Shortcuts          : Start Menu\\Programs\\ShareSafe.lnk and Desktop\\ShareSafe.lnk
  - Icon               : assets/sharesafe.ico (generated with Pillow)

Used by the installer (ShareSafe.pyw --install), the uninstaller (--uninstall) and the
"Start with Windows" switch in the tray menu.
"""
from __future__ import annotations

import os
import subprocess
import sys
import winreg
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # the sharesafe/ folder
ENTRY = ROOT / "ShareSafe.pyw"
ICON = ROOT / "assets" / "sharesafe.ico"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
MENU_KEY = r"Software\Classes\SystemFileAssociations\image\shell\ShareSafe"
VALUE = "ShareSafe"
NO_WINDOW = 0x08000000                                   # CREATE_NO_WINDOW for helper processes


def pythonw() -> str:
    """pythonw.exe next to the running interpreter (no console window)."""
    exe = Path(sys.executable)
    cand = exe.with_name("pythonw.exe")
    return str(cand if cand.exists() else exe)


def command(*args: str) -> str:
    return f'"{pythonw()}" "{ENTRY}"' + "".join(f" {a}" for a in args)


# ---------------- icon ----------------
def ensure_icon() -> Path:
    if ICON.exists():
        return ICON
    from PIL import Image, ImageDraw, ImageFont
    ICON.parent.mkdir(exist_ok=True)
    big = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    d.rounded_rectangle([8, 8, 248, 248], radius=56, fill=(29, 78, 216))
    try:
        f = ImageFont.truetype("segoeuib.ttf", 170)
    except OSError:
        f = ImageFont.load_default()
    d.text((128, 132), "S", font=f, fill="white", anchor="mm")
    big.save(ICON, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return ICON


# ---------------- start with Windows ----------------
def startup_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, VALUE)
            return True
    except OSError:
        return False


def set_startup(on: bool):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, VALUE, 0, winreg.REG_SZ, command("--background"))
        else:
            try:
                winreg.DeleteValue(k, VALUE)
            except OSError:
                pass


# ---------------- right-click "Check with ShareSafe" ----------------
def set_context_menu(on: bool):
    if on:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, MENU_KEY) as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "Check with ShareSafe")
            winreg.SetValueEx(k, "Icon", 0, winreg.REG_SZ, str(ensure_icon()))
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, MENU_KEY + r"\command") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, command('"%1"'))
    else:
        for key in (MENU_KEY + r"\command", MENU_KEY):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
            except OSError:
                pass


def context_menu_enabled() -> bool:
    try:
        winreg.OpenKey(winreg.HKEY_CURRENT_USER, MENU_KEY).Close()
        return True
    except OSError:
        return False


# ---------------- shortcuts ----------------
def _shortcut_paths() -> list[Path]:
    appdata = Path(os.environ["APPDATA"])
    desktop = Path(os.environ["USERPROFILE"]) / "Desktop"
    try:   # the real Desktop folder (may be redirected to OneDrive)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders") as k:
            desktop = Path(winreg.QueryValueEx(k, "Desktop")[0])
    except OSError:
        pass
    return [appdata / r"Microsoft\Windows\Start Menu\Programs\ShareSafe.lnk", desktop / "ShareSafe.lnk"]


def create_shortcuts():
    icon = ensure_icon()
    for lnk in _shortcut_paths():
        lnk.parent.mkdir(parents=True, exist_ok=True)
        ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:SS_LNK);"
              "$s.TargetPath=$env:SS_TARGET;$s.Arguments=$env:SS_ARGS;$s.WorkingDirectory=$env:SS_DIR;"
              "$s.IconLocation=$env:SS_ICON;$s.Description='ShareSafe - hide sensitive info in screenshots';$s.Save()")
        env = dict(os.environ, SS_LNK=str(lnk), SS_TARGET=pythonw(), SS_ARGS=f'"{ENTRY}"',
                   SS_DIR=str(ROOT), SS_ICON=str(icon))
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                       env=env, check=True, creationflags=NO_WINDOW)


def remove_shortcuts():
    for lnk in _shortcut_paths():
        lnk.unlink(missing_ok=True)


def shortcuts_exist() -> list[bool]:
    return [p.exists() for p in _shortcut_paths()]


# ---------------- all at once ----------------
def install():
    ensure_icon()
    create_shortcuts()
    set_context_menu(True)
    set_startup(True)


def uninstall():
    set_startup(False)
    set_context_menu(False)
    remove_shortcuts()


def status() -> dict:
    return {"startup": startup_enabled(), "context_menu": context_menu_enabled(),
            "start_menu_shortcut": shortcuts_exist()[0], "desktop_shortcut": shortcuts_exist()[1]}
