/* ShareSafe scan engine: image -> OCR (Tesseract.js) -> rules -> ML.  Mirrors core/ocr.py + core/pipeline.py.
 *
 * Runs in an extension page that is NOT inside the website:
 *   Chrome  : the offscreen document (offscreen/offscreen.html)
 *   Firefox : the background page
 *   dev mode: the test page itself (no extension)
 * Needs vendor/tesseract.min.js and src/detector.js loaded first.
 */
(function (root) {
  "use strict";
  const S = root.ShareSafe;
  const hasExt = typeof chrome !== "undefined" && chrome.runtime && chrome.runtime.getURL;
  const asset = (p) => (hasExt ? chrome.runtime.getURL(p) : new URL("/" + p, location.href).href);

  let workerPromise = null;
  function getWorker() {
    if (!workerPromise) {
      workerPromise = Tesseract.createWorker("eng", 1, {
        workerPath: asset("vendor/worker.min.js"),
        corePath: asset("vendor/core"),
        langPath: asset("vendor/lang"),
        gzip: true,
        workerBlobURL: false,
        cacheMethod: "none",               // nothing is stored in the browser
      }).then(async (w) => {
        // user_defined_dpi: screenshots carry no DPI, so Tesseract otherwise prints "Estimating
        // resolution as N" to console.error, which Chrome lists as an extension error. Measured on
        // the 100-image eval set: same results with a fixed 300 (see PLAN.md).
        await w.setParameters({ tessedit_pageseg_mode: "3", user_defined_dpi: "300",
                                ...(globalThis.SHARESAFE_TESS_OVERRIDE || {}) });   // override: eval harness only
        return w;
      });
    }
    return workerPromise;
  }

  let modelReady = null;
  function loadModel() {
    if (!modelReady) {
      modelReady = Promise.all([fetch(asset("data/keywords.json")).then((r) => r.json()),
                                fetch(asset("data/classifier.json")).then((r) => r.json())])
        .then(([kw, model]) => S.init(kw, model));
    }
    return modelReady;
  }

  function preprocess(bitmap) {
    const scale = bitmap.height < 1500 ? 2 : 1;
    const c = document.createElement("canvas");
    c.width = bitmap.width * scale;
    c.height = bitmap.height * scale;
    const ctx = c.getContext("2d", { willReadFrequently: true });
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(bitmap, 0, 0, c.width, c.height);
    const img = ctx.getImageData(0, 0, c.width, c.height);
    const d = img.data;
    let sum = 0;
    for (let i = 0; i < d.length; i += 4) {
      const g = (d[i] * 299 + d[i + 1] * 587 + d[i + 2] * 114) / 1000;   // same formula as PIL "L"
      d[i] = d[i + 1] = d[i + 2] = g;
      sum += g;
    }
    if (sum / (d.length / 4) < 110) {                                     // dark mode -> invert
      for (let i = 0; i < d.length; i += 4) d[i] = d[i + 1] = d[i + 2] = 255 - d[i];
    }
    ctx.putImageData(img, 0, 0);
    return { canvas: c, scale };
  }

  async function ocrWords(bitmap) {
    const { canvas, scale } = preprocess(bitmap);
    const worker = await getWorker();
    const { data } = await worker.recognize(canvas, {}, { blocks: true });
    const words = [];
    for (const b of data.blocks || [])
      for (const p of b.paragraphs)
        for (const l of p.lines)
          for (const w of l.words) {
            const text = w.text.trim();
            if (!text || w.confidence < 0) continue;
            words.push({ text: S.fixDigits(text), x: Math.trunc(w.bbox.x0 / scale), y: Math.trunc(w.bbox.y0 / scale),
                         w: Math.max(1, Math.trunc((w.bbox.x1 - w.bbox.x0) / scale)),
                         h: Math.max(1, Math.trunc((w.bbox.y1 - w.bbox.y0) / scale)), line: 0 });
          }
    return S.groupLines(words);
  }

  /** dataUrl of the image -> {cands, secs}. Candidates are plain objects (safe to send as a message). */
  async function scan(dataUrl) {
    const t0 = performance.now();
    const blob = await (await fetch(dataUrl)).blob();
    const bitmap = await createImageBitmap(blob, { imageOrientation: "from-image" });
    await loadModel();
    const cands = S.applyModel(S.detect(await ocrWords(bitmap)));
    bitmap.close();
    return { cands, secs: +((performance.now() - t0) / 1000).toFixed(1) };
  }

  root.ShareSafeEngine = { scan };
})(globalThis);
