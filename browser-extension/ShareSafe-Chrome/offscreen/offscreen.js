"use strict";
// Only answers messages addressed to it by our own background service worker.
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg || msg.target !== "offscreen" || msg.type !== "scan") return false;
  if (sender.id !== chrome.runtime.id) return false;
  ShareSafeEngine.scan(msg.dataUrl)
    .then((res) => sendResponse({ ok: true, ...res }))
    .catch((err) => sendResponse({ ok: false, error: String(err && err.message || err) }));
  return true;   // async response
});
