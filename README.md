# ShareSafe

**ShareSafe finds private information in your screenshots and hides it before you share them.**

It looks for phone numbers (Pakistani and foreign), CNIC numbers, IBANs (Pakistani and foreign), bank
account numbers, card numbers, CVV codes, OTP and PIN codes, and email addresses. Everything happens on
your own computer. Your pictures are never uploaded anywhere.

ShareSafe comes in two parts:

| Part | What it does |
|---|---|
| **Windows app** | Checks every screenshot you take (Win+Shift+S, PrtScn). If it finds private info, it opens and helps you hide it. |
| **Browser extension** (Chrome, Edge, Firefox) | Checks a picture when you upload it to a website, and warns you before the website gets it. |

Made by **Muhammad Sachal (23L-0973)** and **Muhammad Qudama (23L-0852)** for CS3002 Information Security, Fall 2026.

| Windows app | Browser extension |
|---|---|
| ![ShareSafe found private info in a screenshot](docs/screenshots/app_found_private_info.png) | ![ShareSafe warning before an upload](docs/screenshots/extension_warning_chrome.png) |

(All names and numbers in the pictures are fake.)

---

## 0. Download

On this GitHub page click the green **Code** button, then **Download ZIP**. Right-click the downloaded
file, choose **Extract All**, and open the extracted **ShareSafe** folder.
(Or, if you use git: `git clone https://github.com/00Qudama00/ShareSafe.git`)

## 1. Install the Windows app

1. Double-click **`Install ShareSafe.bat`**.
2. Wait until the window says **Done!** (the first time takes a few minutes).
   If Python or Tesseract is missing, the installer asks you and installs it. Just type **Y** and press Enter.
3. Close the window. That's it. ShareSafe is now running and starts by itself every time you turn on your computer.

You will see a small blue **S** icon next to the clock (click **^** if it is hidden).

## 2. Use the Windows app

- **Take screenshots as usual.**
  - If the screenshot is fine, nothing happens.
  - If it shows private info, ShareSafe opens by itself and marks it in red.
    Click **Hide info & copy image**, then paste (Ctrl+V) in WhatsApp, email, or anywhere.
- **Check a saved picture:** right-click it and choose **Check with ShareSafe**
  (on Windows 11, first click *Show more options*).
- **Pause or quit:** right-click the blue **S** icon next to the clock.

## 3. Install the browser extension

The ready-to-install files are in the **`browser-extension`** folder.

**Chrome or Edge**
1. Open `chrome://extensions` (Edge: `edge://extensions`).
2. Turn on **Developer mode** (top right corner).
3. Click **Load unpacked** and choose the folder **`browser-extension\ShareSafe-Chrome`**.

**Firefox**
1. Open `about:debugging#/runtime/this-firefox`.
2. Click **Load Temporary Add-on…** and choose the file **`browser-extension\ShareSafe-Firefox.xpi`**.
3. Open `about:addons`, click **ShareSafe**, open the **Permissions** tab and turn on
   **Access your data for all websites**.
4. Firefox removes temporary add-ons when it closes, so repeat these steps after restarting Firefox.

Now upload a picture on any website. If it has private info, ShareSafe shows a warning with three choices:
**Redact & upload safe copy**, **Upload original anyway**, or **Cancel upload**.

## 4. Remove ShareSafe

- Windows app: double-click **`Uninstall ShareSafe.bat`**.
- Extension: remove it from `chrome://extensions` or `about:addons`.

---

## More help

- **[User Guide](docs/USER_GUIDE.md)**: step by step, with pictures.
- **[How to run the code](docs/HOW_TO_RUN_THE_CODE.md)**: for developers and the course evaluation (tests, training the model, evaluation).
- **Something not working?** See *Problems and fixes* at the end of the User Guide.

## What is in this folder

| Folder / file | What it is |
|---|---|
| `Install ShareSafe.bat`, `Uninstall ShareSafe.bat` | Install / remove the Windows app |
| `ShareSafe.pyw` | Starts the Windows app (the installer runs it for you) |
| `browser-extension/` | Ready-to-install extension for Chrome and Firefox |
| `core/` | Detection rules, OCR, ML model use, redaction (shared by everything) |
| `desktop/` | Windows app (tray icon, review window, Windows setup) |
| `extension-source/` | Source code of the browser extension (and a test page) |
| `ml/` | Dataset generator, model training and evaluation |
| `models/` | Trained model and evaluation results |
| `data/` | Synthetic dataset and 100 test screenshots (all fake data) |
| `shared/` | Keyword lists used by both the app and the extension |
| `tests/` | Automated tests |
| `setup/` | Installer scripts |
| `docs/` | User guide, developer guide and screenshots |
