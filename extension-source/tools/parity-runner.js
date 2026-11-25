// Used by tests/test_parity.py: reads JSON from stdin, runs the JS detector/model, prints JSON.
const S = require("../src/detector.js");
let input = "";
process.stdin.on("data", (d) => (input += d));
process.stdin.on("end", () => {
  const job = JSON.parse(input);
  S.init(job.keywords, job.model);
  const out = {
    docs: job.docs.map((words) => S.applyModel(S.detect(words)).map((c) => ({
      category: c.category, text: c.text, bbox: c.bbox, rule_valid: c.rule_valid, masked: c.masked,
      context: c.context, score: c.score, sensitive: c.sensitive, risk: c.risk }))),
    fix_digits: job.tokens.map(S.fixDigits),
    mask: job.tokens.map(S.mask),
    lines: S.groupLines(job.loose_words.map((w) => ({ ...w }))).map((w) => [w.text, w.line]),
  };
  process.stdout.write(JSON.stringify(out));
});
