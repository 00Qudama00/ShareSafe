// Copies the Tesseract.js files the extension needs into ../vendor and the shared
// keyword list + trained model into ../data.  Run:  cd extension-source/tools && npm install && npm run vendor
const fs = require("fs");
const path = require("path");
const nm = path.join(__dirname, "node_modules");
const ext = path.join(__dirname, "..");
const copies = [
  ["tesseract.js/dist/tesseract.min.js", "vendor/tesseract.min.js"],
  ["tesseract.js/dist/worker.min.js", "vendor/worker.min.js"],
  ["tesseract.js/LICENSE.md", "vendor/LICENSE-tesseract.js.md"],
  ["tesseract.js-core/tesseract-core-lstm.wasm.js", "vendor/core/tesseract-core-lstm.wasm.js"],
  ["tesseract.js-core/tesseract-core-simd-lstm.wasm.js", "vendor/core/tesseract-core-simd-lstm.wasm.js"],
  ["tesseract.js-core/tesseract-core-relaxedsimd-lstm.wasm.js", "vendor/core/tesseract-core-relaxedsimd-lstm.wasm.js"],
  ["@tesseract.js-data/eng/4.0.0/eng.traineddata.gz", "vendor/lang/eng.traineddata.gz"],
];
for (const [from, to] of copies) {
  const src = path.join(nm, from);
  if (!fs.existsSync(src)) { console.warn("missing (skipped):", from); continue; }
  fs.mkdirSync(path.dirname(path.join(ext, to)), { recursive: true });
  fs.copyFileSync(src, path.join(ext, to));
  console.log("copied", to);
}
// shared files from the Python side (single source of truth)
fs.mkdirSync(path.join(ext, "data"), { recursive: true });
fs.copyFileSync(path.join(ext, "..", "shared", "keywords.json"), path.join(ext, "data", "keywords.json"));
fs.copyFileSync(path.join(ext, "..", "models", "classifier.json"), path.join(ext, "data", "classifier.json"));
console.log("copied data/keywords.json and data/classifier.json");
