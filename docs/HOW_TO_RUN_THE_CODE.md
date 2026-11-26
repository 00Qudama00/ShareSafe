# How to Run the Code

This page is for developers and for the course evaluation. Normal users only need the
[README](../README.md) and the [User Guide](USER_GUIDE.md).

All commands are run in **PowerShell** from inside the **ShareSafe** project folder (the folder that has `README.md`).

## 1. Requirements

| Needed for | What |
|---|---|
| Everything | Windows 10/11, **Python 3.10+** |
| Reading text from images | **Tesseract OCR 5** (`winget install UB-Mannheim.TesseractOCR`) |
| Python packages | `pip install -r requirements.txt` (Pillow, pytesseract, PySide6, numpy, scikit-learn, pytest) |
| Extension tests and rebuilding the extension | **Node.js 18+** (only for the Python/JavaScript check and `npm`) |

The app on its own only needs `requirements-app.txt`, which is what the installer uses.

## 2. Run the programs

```powershell
pythonw ShareSafe.pyw                 # Windows app (tray icon + automatic screenshot checking)
python  -m desktop                    # only the review window, without the tray (handy for testing)

python -m core.cli scan   picture.png                         # list what ShareSafe finds
python -m core.cli redact picture.png -o safe.png --style solid  # make a safe copy (solid | blur | pixelate)
python -m core.cli meta   photo.jpg                           # show hidden EXIF / GPS data
```

Browser extension test page (has three kinds of upload boxes and sample pictures with fake data):

```powershell
python -m http.server 8765 --directory extension-source
```
Then open http://localhost:8765/testpage/index.html with the extension installed.
Adding `?dev=1` to the address runs the extension code inside the page, so it works even without installing.

## 3. Run the tests

```powershell
python -m pytest -q
```

The tests check: the checksum rules (Luhn, IBAN mod-97, CNIC, phone), the detector, OCR fixes, redaction,
metadata removal, that the original file is never changed, that the Python and JavaScript versions give
exactly the same results, the review window, the tray app (clean screenshot shows nothing, private
screenshot opens the window, the safe copy is not checked again) and the window behaviour.

## 4. Train the model again

```powershell
python -m ml.generate_dataset     # makes data/synthetic.jsonl.gz (28,000 fake documents, 22 styles, with labels)
python -m ml.build_ocr_training   # renders 3,000 screenshots and reads them with real Tesseract OCR
                                  # -> data/ocr_train.jsonl.gz (takes about 10 minutes)
python -m ml.train                # trains Logistic Regression and Random Forest, prints the comparison,
                                  # saves models/classifier.json and models/metrics.json
```

After retraining, copy the new model into the browser extension and rebuild it (section 6).

## 5. Run the evaluation on screenshots

```powershell
python -m ml.render_screenshots   # makes 100 fake screenshots + answers in data/eval_images
python -m ml.evaluate_images      # real OCR on all 100, rules-only vs rules+ML, redaction checks
                                  # results are saved in models/image_eval.json

# the large, harder test set (1,000 screenshots, half with small text, blur or JPEG damage):
python -m ml.render_screenshots --n 1000 --seed 4242 --hard 0.5 --out ../_work/eval_large
python -m ml.evaluate_images --folder ../_work/eval_large --out models/image_eval_large.json --no-redaction --workers 6
```

## 6. Rebuild the browser extension

After changing anything in `extension-source` (or after retraining the model):

```powershell
cd extension-source\tools; npm install; npm run vendor; cd ..\..   # only needed after retraining:
                                                                   # copies the model + Tesseract.js files
python extension-source\tools\build.py                             # makes browser-extension\ShareSafe-Chrome
                                                                   # and browser-extension\ShareSafe-Firefox.xpi
```

## 7. Code map

| Path | What it does |
|---|---|
| `core/validators.py` | Luhn (cards), IBAN mod-97, Pakistani mobile and CNIC checks |
| `core/detector.py` | Finds candidates in OCR words with regular expressions, reads nearby words, sets the box to hide |
| `core/features.py`, `core/classifier.py` | Turns a candidate into numbers and runs the Logistic Regression model |
| `core/ocr.py` | Tesseract OCR with dark-mode and small-text handling, groups words into lines |
| `core/redact.py` | Solid / blur / pixelate, saving without metadata, SHA-256 of the original |
| `core/pipeline.py`, `core/cli.py` | Puts the steps together, command line tool |
| `desktop/tray.py` | Background app: tray icon, clipboard watching, single instance |
| `desktop/app.py` | Review window |
| `desktop/winintegration.py` | Start-up entry, right-click menu, shortcuts (current user only) |
| `ml/` | Dataset generator, training, screenshot rendering and evaluation |
| `extension-source/src/` | `content.js` (catches uploads, shows warning), `detector.js` (same rules + model in JavaScript), `engine.js` (Tesseract.js OCR), `background*.js` |
| `extension-source/offscreen/` | Hidden extension page where OCR runs in Chrome |
| `shared/keywords.json` | Keyword lists used by both Python and JavaScript |
