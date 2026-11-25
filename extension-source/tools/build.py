"""Build the ready-to-install browser extensions from this source folder.

    python extension-source/tools/build.py          (run from the sharesafe folder)

Output (the only things a user needs):
    browser-extension/ShareSafe-Chrome/      Chrome / Edge: chrome://extensions > Load unpacked > this folder
    browser-extension/ShareSafe-Firefox.xpi  Firefox: about:debugging > Load Temporary Add-on > this file

Why two versions: Chrome needs "background.service_worker" and the "offscreen" permission, Firefox needs
"background.scripts" and has no offscreen API. One shared manifest gave a warning in each browser.
"""
import json
import shutil
import tempfile
import zipfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
SRC = TOOLS.parent                                   # extension-source/
OUT = SRC.parent / "browser-extension"
SKIP = {"tools", "testpage", "manifest.json"}        # developer-only parts are not shipped


def copy_extension(dest: Path, manifest_file: Path, drop: tuple[str, ...]) -> Path:
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for item in SRC.iterdir():
        if item.name in SKIP:
            continue
        (shutil.copytree if item.is_dir() else shutil.copy2)(item, dest / item.name)
    for rel in drop:                                 # files only the other browser needs
        target = dest / rel
        shutil.rmtree(target) if target.is_dir() else target.unlink(missing_ok=True)
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return dest


def main():
    OUT.mkdir(exist_ok=True)
    chrome = copy_extension(OUT / "ShareSafe-Chrome", SRC / "manifest.json", drop=("src/background.firefox.js",))

    with tempfile.TemporaryDirectory() as tmp:       # Firefox: build in a temp folder, ship one .xpi file
        firefox = copy_extension(Path(tmp) / "firefox", TOOLS / "manifest.firefox.json",
                                 drop=("offscreen", "src/background.js"))
        xpi = OUT / "ShareSafe-Firefox.xpi"
        with zipfile.ZipFile(xpi, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(firefox.rglob("*")):
                if f.is_file():
                    z.write(f, f.relative_to(firefox).as_posix())
    print(f"built {chrome}\nbuilt {xpi}")


if __name__ == "__main__":
    main()
