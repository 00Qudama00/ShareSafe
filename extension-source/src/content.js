/* ShareSafe content script: catches image uploads BEFORE the page sees them.
 *
 * 1. <input type="file"> "change" (+ "input")   2. drag-and-drop "drop"
 * Both are caught in the capture phase on window (runs before the page's own handlers). Each image is
 * sent to the extension's OCR engine (offscreen document / background, never a server), then a warning
 * is shown in a CLOSED shadow root, so page scripts cannot read or restyle it. After the user decides:
 *   - safe copy / original -> the files are put back and the event is fired again
 *   - cancel               -> the selection is cleared, nothing reaches the page
 */
(() => {
  "use strict";
  if (window.__sharesafeLoaded) return;
  window.__sharesafeLoaded = true;

  const S = globalThis.ShareSafe;                 // detector.js (for mask())
  const hasExt = typeof chrome !== "undefined" && chrome.runtime && chrome.runtime.id;
  const SCAN_TYPES = ["image/png", "image/jpeg", "image/webp", "image/bmp"];
  const PAD = 3;
  const MAX_RESTORES = 3;
  let replaying = false;          // set while we re-fire events ourselves (dispatchEvent is synchronous)
  let enabled = true;
  const log = (...a) => console.info("[ShareSafe]", ...a);

  if (hasExt && chrome.storage) {
    chrome.storage.local.get({ enabled: true }, (v) => { enabled = v.enabled; });
    chrome.storage.onChanged.addListener((ch) => { if (ch.enabled) enabled = ch.enabled.newValue; });
  }
  const isImage = (f) => SCAN_TYPES.includes(f.type);

  function bumpStat(key) {
    if (!hasExt || !chrome.storage) return;
    chrome.storage.local.get({ [key]: 0 }, (v) => chrome.storage.local.set({ [key]: v[key] + 1 }));
  }

  function replay(target, ev) {
    replaying = true;
    try { target.dispatchEvent(ev); } finally { replaying = false; }
  }

  // ---------------- OCR request (local only) ----------------
  const toDataUrl = (file) => new Promise((res, rej) => {
    const r = new FileReader();
    r.onload = () => res(r.result);
    r.onerror = () => rej(r.error);
    r.readAsDataURL(file);
  });

  async function requestScan(file) {
    const dataUrl = await toDataUrl(file);
    if (hasExt) {
      const res = await chrome.runtime.sendMessage({ target: "background", type: "scan", dataUrl });
      if (!res || !res.ok) throw new Error(res ? res.error : "no answer from the ShareSafe engine");
      return res;
    }
    return globalThis.ShareSafeEngine.scan(dataUrl);      // dev mode: engine loaded in the test page
  }

  // ---------------- redaction (mirrors core/redact.py) ----------------
  function redactCanvas(bitmap, boxes, style) {
    const c = document.createElement("canvas");
    c.width = bitmap.width;
    c.height = bitmap.height;
    const ctx = c.getContext("2d");
    ctx.drawImage(bitmap, 0, 0);
    for (const [x, y, w, h] of boxes) {
      const x0 = Math.max(0, x - PAD), y0 = Math.max(0, y - PAD);
      const x1 = Math.min(c.width, x + w + PAD), y1 = Math.min(c.height, y + h + PAD);
      if (x1 <= x0 || y1 <= y0) continue;
      if (style === "solid") {
        ctx.fillStyle = "#000";
        ctx.fillRect(x0, y0, x1 - x0, y1 - y0);
      } else if (style === "blur") {
        ctx.save();
        ctx.beginPath();
        ctx.rect(x0, y0, x1 - x0, y1 - y0);
        ctx.clip();
        ctx.filter = `blur(${Math.max(6, Math.floor((y1 - y0) / 2))}px)`;
        ctx.drawImage(c, x0, y0, x1 - x0, y1 - y0, x0, y0, x1 - x0, y1 - y0);
        ctx.restore();
      } else {
        const block = Math.max(6, Math.floor((y1 - y0) / 2));
        const sw = Math.max(1, Math.floor((x1 - x0) / block)), sh = Math.max(1, Math.floor((y1 - y0) / block));
        const small = document.createElement("canvas");
        small.width = sw;
        small.height = sh;
        small.getContext("2d").drawImage(c, x0, y0, x1 - x0, y1 - y0, 0, 0, sw, sh);
        ctx.imageSmoothingEnabled = false;
        ctx.drawImage(small, 0, 0, sw, sh, x0, y0, x1 - x0, y1 - y0);
        ctx.imageSmoothingEnabled = true;
      }
    }
    return c;
  }

  // ---------------- warning UI (closed shadow root) ----------------
  const CSS = `
    :host { all: initial; }
    * { box-sizing: border-box; font-family: "Segoe UI", system-ui, sans-serif; }
    .backdrop { position: fixed; inset: 0; background: rgba(15,23,42,.55); display: flex; align-items: center;
                justify-content: center; padding: 16px; z-index: 2147483647; }
    .card { background: #fff; color: #111827; border-radius: 12px; box-shadow: 0 20px 50px rgba(0,0,0,.35);
            width: min(980px, 100%); max-height: 100%; overflow: auto; padding: 20px 24px; font-size: 14px; }
    .head { display: flex; align-items: center; gap: 12px; }
    .logo { width: 32px; height: 32px; border-radius: 8px; background: #1d4ed8; color: #fff; font-weight: 700;
            display: grid; place-items: center; flex: none; }
    h1 { font-size: 18px; margin: 0; font-weight: 600; }
    .sub { color: #4b5563; margin: 8px 0 14px; }
    .spinner { width: 28px; height: 28px; border: 3px solid #dbeafe; border-top-color: #1d4ed8; border-radius: 50%;
               animation: spin .9s linear infinite; margin: 10px auto 18px; }
    @keyframes spin { to { transform: rotate(360deg); } }
    .body { display: flex; gap: 18px; flex-wrap: wrap; }
    .prev { flex: 1 1 420px; background: #f3f4f6; border-radius: 8px; padding: 8px; display: flex; justify-content: center; }
    canvas { max-width: 100%; height: auto; border-radius: 4px; }
    .side { flex: 1 1 280px; display: flex; flex-direction: column; gap: 10px; }
    .label { font-weight: 600; } .hint { font-weight: 400; color: #6b7280; }
    ul { list-style: none; margin: 0; padding: 0; max-height: 260px; overflow: auto; border: 1px solid #e5e7eb; border-radius: 8px; }
    li { padding: 7px 10px; border-bottom: 1px solid #f1f5f9; display: flex; gap: 8px; align-items: center; }
    li:last-child { border-bottom: 0; }
    .risk { font-size: 11px; font-weight: 700; padding: 1px 6px; border-radius: 4px; color: #fff; }
    .high { background: #dc2626; } .medium { background: #ea8c00; } .low { background: #9ca3af; }
    .val { font-family: Consolas, monospace; }
    .row { display: flex; gap: 8px; align-items: center; } select { flex: 1; padding: 5px; font: inherit; }
    .warn { color: #b45309; font-size: 13px; min-height: 1em; margin: 0; }
    .actions { display: flex; gap: 10px; justify-content: flex-end; flex-wrap: wrap; margin-top: 16px; }
    button { font: inherit; padding: 9px 14px; border-radius: 8px; cursor: pointer; border: 1px solid #d1d5db; background: #fff; color: #111827; }
    button.primary { background: #1d4ed8; border-color: #1d4ed8; color: #fff; font-weight: 600; }
    .foot { color: #6b7280; font-size: 12px; margin: 14px 0 0; }
    [hidden] { display: none !important; }`;

  const HTML = `
    <div class="backdrop"><div class="card" role="dialog" aria-label="ShareSafe">
      <div class="head"><span class="logo">S</span><h1 id="title">ShareSafe is checking your image…</h1></div>
      <p class="sub" id="sub">Scanning on your device. Nothing is uploaded until you decide.</p>
      <div class="spinner" id="spinner"></div>
      <div id="review" hidden>
        <div class="body">
          <div class="prev"><canvas id="preview"></canvas></div>
          <div class="side">
            <div class="label">Findings <span class="hint">(ticked items will be hidden)</span></div>
            <ul id="list"></ul>
            <label class="row">Style <select id="style">
              <option value="solid">Solid (recommended)</option><option value="blur">Blur</option>
              <option value="pixelate">Pixelate</option></select></label>
            <p class="warn" id="styleWarn"></p>
            <label class="row"><input type="checkbox" id="showRedacted"> Preview redacted</label>
          </div>
        </div>
        <div class="actions">
          <button id="cancel">Cancel upload</button>
          <button id="original">Upload original anyway</button>
          <button id="safe" class="primary">Redact &amp; upload safe copy</button>
        </div>
      </div>
      <div id="error" hidden>
        <p class="warn" id="errorText"></p>
        <div class="actions"><button id="errCancel">Cancel upload</button>
          <button id="errOriginal">Upload original anyway</button></div>
      </div>
      <p class="foot">ShareSafe cannot guarantee an image is safe. Please review before sharing.</p>
    </div></div>`;

  /** Shows the panel for one file. Resolves to a File (safe copy or original) or null (cancel). */
  function scanFile(file) {
    return new Promise((resolve) => {
      const host = document.createElement("sharesafe-panel");
      host.style.cssText = "all:initial;position:fixed;inset:0;z-index:2147483647;display:block;";
      const root = host.attachShadow({ mode: "closed" });
      const style = document.createElement("style");
      style.textContent = CSS;
      // static template only (OCR text is always added later with textContent, never parsed as HTML)
      const parsed = new DOMParser().parseFromString(HTML, "text/html");
      root.append(style, ...[...parsed.body.childNodes].map((n) => document.importNode(n, true)));
      const $ = (id) => root.getElementById(id);

      let done = false, restores = 0, bitmap = null, cands = [];
      const finish = (value, action) => {
        if (done) return;
        done = true;
        watchdog.disconnect();
        host.remove();
        if (bitmap) bitmap.close();
        bumpStat("scanned");
        if (action === "safe") bumpStat("redacted");
        log(`decision for ${file.name}: ${action}`);
        resolve(value);
      };

      // watchdog: put the panel back if a page script / another extension removes it
      const watchdog = new MutationObserver(() => {
        if (done || host.isConnected) return;
        if (restores < MAX_RESTORES) {
          restores++;
          log(`panel was removed by another script, restoring (${restores}/${MAX_RESTORES})`);
          document.documentElement.appendChild(host);
        } else {
          finish(window.confirm(`ShareSafe could not show its warning for "${file.name}".\n\n` +
                                "Upload this image WITHOUT checking it?") ? file : null, "fallback-dialog");
        }
      });
      watchdog.observe(document.documentElement, { childList: true, subtree: true });
      document.documentElement.appendChild(host);

      const checked = () => cands.filter((c) => c.checked).map((c) => c.bbox);

      function draw() {
        const cv = $("preview");
        cv.width = bitmap.width;
        cv.height = bitmap.height;
        const ctx = cv.getContext("2d");
        if ($("showRedacted").checked) { ctx.drawImage(redactCanvas(bitmap, checked(), $("style").value), 0, 0); return; }
        ctx.drawImage(bitmap, 0, 0);
        const colours = { high: "#dc2626", medium: "#ea8c00", low: "#9ca3af" };
        ctx.lineWidth = Math.max(2, bitmap.width / 400);
        for (const c of cands) {
          const [x, y, w, h] = c.bbox;
          ctx.setLineDash(c.checked ? [] : [6, 4]);
          ctx.strokeStyle = colours[c.risk];
          ctx.strokeRect(x - PAD, y - PAD, w + 2 * PAD, h + 2 * PAD);
          if (c.checked) { ctx.fillStyle = colours[c.risk] + "40"; ctx.fillRect(x - PAD, y - PAD, w + 2 * PAD, h + 2 * PAD); }
        }
      }

      function updateWarn() {
        const high = cands.some((c) => c.checked && c.risk === "high");
        $("styleWarn").textContent = $("style").value !== "solid" && high
          ? "Blur / pixelate can sometimes be reversed for short numbers. Solid is safer." : "";
      }

      async function makeSafeCopy() {
        const type = ["image/png", "image/jpeg", "image/webp"].includes(file.type) ? file.type : "image/png";
        const canvas = redactCanvas(bitmap, checked(), $("style").value);   // pixels only -> no EXIF/GPS
        const blob = await new Promise((res) => canvas.toBlob(res, type, 0.95));
        const name = type === file.type ? file.name : file.name.replace(/\.[^.]+$/, "") + ".png";
        return new File([blob], name, { type, lastModified: Date.now() });
      }

      function showReview(n, secs) {
        $("spinner").hidden = true;
        $("review").hidden = false;
        $("title").textContent = `Sensitive information found in "${file.name}"`;
        $("sub").textContent = `${n} item(s) look sensitive (scanned locally in ${secs}s). Hide them before uploading?`;
        cands.sort((a, b) => (+b.sensitive - +a.sensitive) || (b.score - a.score));
        cands.forEach((c, i) => {
          c.checked = c.sensitive;
          const li = document.createElement("li");
          const cb = document.createElement("input");
          cb.type = "checkbox";
          cb.checked = c.checked;
          cb.id = "c" + i;
          cb.addEventListener("change", () => { c.checked = cb.checked; draw(); updateWarn(); });
          const risk = document.createElement("span");
          risk.className = "risk " + c.risk;
          risk.textContent = c.risk.toUpperCase();
          const lab = document.createElement("label");
          lab.htmlFor = cb.id;
          const val = document.createElement("span");
          val.className = "val";
          val.textContent = S.mask(c.text);
          lab.append(c.category + " ", val);
          li.append(cb, risk, lab);
          $("list").append(li);
        });
        $("style").onchange = () => { draw(); updateWarn(); };
        $("showRedacted").onchange = draw;
        $("cancel").onclick = () => finish(null, "cancel");
        $("original").onclick = () => finish(file, "original");
        $("safe").onclick = async () => {
          root.querySelectorAll("button").forEach((b) => { b.disabled = true; });
          finish(await makeSafeCopy(), "safe");
        };
        updateWarn();
        draw();
        $("safe").focus();
      }

      function showError(err) {
        log("scan failed:", err);
        $("spinner").hidden = true;
        $("error").hidden = false;
        $("title").textContent = "ShareSafe could not scan this image";
        $("sub").textContent = "";
        $("errorText").textContent = String(err && err.message ? err.message : err);
        $("errCancel").onclick = () => finish(null, "cancel");
        $("errOriginal").onclick = () => finish(file, "original");
      }

      (async () => {
        try {
          bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
          const res = await requestScan(file);
          cands = res.cands;
          const n = cands.filter((c) => c.sensitive).length;
          log(`${file.name}: ${cands.length} candidate(s), ${n} sensitive, ${res.secs}s`);
          if (n === 0) finish(file, "clean");
          else showReview(n, res.secs);
        } catch (e) {
          showError(e);
        }
      })();
    });
  }

  /** Returns the new list of files, or null if the user cancelled. */
  async function processFiles(files) {
    const out = [];
    for (const f of files) {
      if (!isImage(f)) { out.push(f); continue; }
      const r = await scanFile(f);
      if (r === null) return null;
      out.push(r);
    }
    return out;
  }

  const toDataTransfer = (files) => { const dt = new DataTransfer(); files.forEach((f) => dt.items.add(f)); return dt; };

  // ---- 1. file inputs ----
  window.addEventListener("change", async (e) => {
    const input = e.target;
    if (!enabled || replaying || !(input instanceof HTMLInputElement) || input.type !== "file") return;
    const files = [...(input.files || [])];
    if (!files.some(isImage)) return;
    e.stopImmediatePropagation();          // the page does not see this selection yet
    log("holding upload of", files.map((f) => f.name).join(", "));
    const result = await processFiles(files);
    if (result === null) { input.value = ""; log("upload cancelled"); return; }
    input.files = toDataTransfer(result).files;
    for (const type of ["input", "change"]) replay(input, new Event(type, { bubbles: true }));
    log("released", result.map((f) => `${f.name} (${f.size} bytes)`).join(", "));
  }, true);

  // input events fire just before change for file inputs; hold them back too
  window.addEventListener("input", (e) => {
    const t = e.target;
    if (enabled && !replaying && t instanceof HTMLInputElement && t.type === "file" &&
        [...(t.files || [])].some(isImage)) e.stopImmediatePropagation();
  }, true);

  // ---- 2. drag and drop ----
  window.addEventListener("drop", async (e) => {
    if (!enabled || replaying || !e.dataTransfer) return;
    const files = [...e.dataTransfer.files];
    if (!files.some(isImage)) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    log("holding drop of", files.map((f) => f.name).join(", "));
    const target = e.target, x = e.clientX, y = e.clientY;
    const result = await processFiles(files);
    if (result === null) { log("drop cancelled"); return; }
    replay(target, new DragEvent("drop", { bubbles: true, cancelable: true, clientX: x, clientY: y,
                                           dataTransfer: toDataTransfer(result) }));
    log("released drop", result.map((f) => `${f.name} (${f.size} bytes)`).join(", "));
  }, true);
})();
