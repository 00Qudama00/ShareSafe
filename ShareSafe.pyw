"""ShareSafe — start here.

    ShareSafe.pyw                 open ShareSafe (starts it in the tray if it is not running)
    ShareSafe.pyw --background    start silently in the tray (used at Windows start-up)
    ShareSafe.pyw picture.png     check that picture
    ShareSafe.pyw --install       set up shortcuts, right-click menu, start-with-Windows (Install ShareSafe.bat)
    ShareSafe.pyw --uninstall     remove all of that again (Uninstall ShareSafe.bat)
"""
import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

# pythonw.exe has no console: keep a small log so problems can still be diagnosed.
LOG_DIR = Path(os.environ.get("LOCALAPPDATA", ROOT)) / "ShareSafe"
LOG_DIR.mkdir(parents=True, exist_ok=True)
logging.basicConfig(filename=LOG_DIR / "sharesafe.log", level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")
if sys.stdout is None:                       # started with pythonw
    sys.stdout = sys.stderr = open(os.devnull, "w")
sys.excepthook = lambda t, v, tb: logging.error("unhandled error", exc_info=(t, v, tb))

# Own Windows app identity: notifications and the taskbar say "ShareSafe" instead of "Python".
try:
    import ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ShareSafe.App")
except Exception:
    pass

from desktop.tray import main  # noqa: E402

logging.info("start %s", sys.argv[1:])
sys.exit(main())
