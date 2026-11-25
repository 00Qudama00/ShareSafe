/* ShareSafe background for Firefox.
 * Firefox has no offscreen API, but its MV3 background is an event page with a DOM, so the OCR engine
 * (vendor/tesseract.min.js + src/detector.js + src/engine.js, loaded before this file) runs right here.
 * Only messages from our own content scripts are accepted. Chrome uses src/background.js instead.
 */
"use strict";

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg || msg.target !== "background" || msg.type !== "scan") return false;
  if (sender.id !== chrome.runtime.id || !sender.tab) return false;   // only our content scripts
  globalThis.ShareSafeEngine.scan(msg.dataUrl)
    .then((res) => sendResponse({ ok: true, ...res }))
    .catch((err) => sendResponse({ ok: false, error: String(err && err.message || err) }));
  return true;
});
