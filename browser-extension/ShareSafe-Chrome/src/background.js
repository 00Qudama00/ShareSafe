/* ShareSafe background.
 * Chrome service worker: forwards scan requests to the offscreen document (OCR needs a DOM + Workers).
 * Firefox uses src/background.firefox.js instead (no offscreen API there).
 * Only messages from our own content scripts are accepted.
 */
"use strict";

const OFFSCREEN_URL = "offscreen/offscreen.html";
let creating = null;

async function ensureOffscreen() {
  const existing = await chrome.runtime.getContexts({
    contextTypes: ["OFFSCREEN_DOCUMENT"], documentUrls: [chrome.runtime.getURL(OFFSCREEN_URL)] });
  if (existing.length) return;
  if (!creating) {
    creating = chrome.offscreen.createDocument({
      url: OFFSCREEN_URL, reasons: ["WORKERS"],
      justification: "Run the local OCR engine (Tesseract.js WebAssembly worker) to check images before upload.",
    }).finally(() => { creating = null; });
  }
  await creating;
}

async function scan(dataUrl) {
  await ensureOffscreen();
  return chrome.runtime.sendMessage({ target: "offscreen", type: "scan", dataUrl });
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg || msg.target !== "background" || msg.type !== "scan") return false;
  if (sender.id !== chrome.runtime.id || !sender.tab) return false;   // only our content scripts
  scan(msg.dataUrl)
    .then(sendResponse)
    .catch((err) => sendResponse({ ok: false, error: String(err && err.message || err) }));
  return true;
});
