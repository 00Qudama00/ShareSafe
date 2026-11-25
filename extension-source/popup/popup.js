"use strict";
const box = document.getElementById("enabled");
chrome.storage.local.get({ enabled: true, scanned: 0, redacted: 0 }, (v) => {
  box.checked = v.enabled;
  document.getElementById("scanned").textContent = v.scanned;
  document.getElementById("redacted").textContent = v.redacted;
});
box.addEventListener("change", () => chrome.storage.local.set({ enabled: box.checked }));
