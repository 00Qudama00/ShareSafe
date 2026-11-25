/* ShareSafe detector + features + model, JavaScript port of core/detector.py,
 * core/validators.py, core/features.py and core/classifier.py.
 * Must stay in sync with the Python code: tests/test_parity.py runs both on the same
 * input and compares the results.
 *
 * Works in the browser (window.ShareSafe) and in Node (module.exports) for testing.
 */
(function (root) {
  "use strict";

  const CATEGORIES = ["PHONE", "EMAIL", "CNIC", "IBAN", "BANK_ACCOUNT", "CARD", "OTP"];
  const PRIORITY = { EMAIL: 0, IBAN: 1, CNIC: 2, CARD: 3, PHONE: 4, BANK_ACCOUNT: 5, OTP: 6 };
  const BASE_RISK = { CNIC: "high", CARD: "high", IBAN: "high", BANK_ACCOUNT: "high", OTP: "high",
                      PHONE: "medium", EMAIL: "medium" };

  // Same regexes as core/detector.py PATTERNS (same order matters for ties).
  const PATTERNS = [
    ["EMAIL", /[A-Za-z0-9._%+-]+ ?@ ?[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}/g],   // split at @
    ["EMAIL", /[A-Za-z0-9._%+-]{3,}@[A-Za-z][A-Za-z0-9-]{2,}(?:\.[A-Za-z0-9-]+)*\.?(?![A-Za-z0-9-])/g],  // ending lost
    ["IBAN", /\bPK\d{2} ?[A-Z]{4}(?: ?\d){16}\b/gi],     // one stray OCR space allowed anywhere
    ["IBAN", /\b(?!PK)[A-Z]{2}\d{2} ?[A-Z0-9]{4}(?: ?[A-Z0-9]{1,4}){2,7}\b/g],   // other countries
    ["PHONE", /(?<![\d+])(?:(?:\+|00)?92[ -]?|0)3\d{2}[ -]?\d{3}[ -]?\d{4}(?!\d)/g],
    ["PHONE", /(?<![\w+])\+(?!92)\d{1,3}[ -]?(?:\(\d{1,4}\)[ -]?)?\d{2,5}(?:[ -]?\d{2,5}){1,4}(?!\d)/g],
    ["CNIC", /(?<!\d)\d{5}[ -]?\d{7}[ -]?\d(?!\d)/g],
    ["CARD", /(?<!\d)(?:\d{4}[ -]?){3}\d{1,7}(?!\d)|(?<!\d)\d{4}[ -]?\d{6}[ -]?\d{5}(?!\d)/g],
    ["BANK_ACCOUNT", /(?<![\d-])\d{10,20}(?![\d-])/g],
    ["BANK_ACCOUNT", /(?<![\d-])\d{3,5}-\d{6,12}(?:-\d{1,3})?(?![\d-])/g],      // dashed bank formats
    ["OTP", /(?<![\w.,\/-])(?<!\d:)\d{3,8}(?![\w,\/-])(?!:\d)(?!\.\d)/g],      // 3 digits only after CVV
  ];
  const CVV_WORDS = new Set(["cvv", "cvc", "csc", "cid", "cw", "cwv", "cvwv", "cve", "cv", "cvw", "ccv"]);
  const MASKED = /[*xX•]{2,}[ -]?$/;
  const LENGTH_GROUPS = [[3, 3], [4, 4], [5, 6], [7, 9], [10, 12], [13, 13], [14, 16], [17, 99]];

  let KW = null, MODEL = null;

  function init(keywords, model) {
    KW = keywords;
    MODEL = model || null;
  }

  // ---------------- validators ----------------
  const digitsOnly = (s) => s.replace(/\D/g, "");

  function luhnValid(s) {
    const d = digitsOnly(s);
    if (d.length < 13 || d.length > 19) return false;
    let total = 0;
    for (let i = 0; i < d.length; i++) {
      let n = +d[d.length - 1 - i];
      if (i % 2 === 1) { n *= 2; if (n > 9) n -= 9; }
      total += n;
    }
    return total % 10 === 0;
  }

  const IBAN_LENGTHS = { PK: 24, AE: 23, SA: 24, GB: 22, DE: 22, TR: 26, FR: 27, NL: 18,
                         IT: 27, ES: 24, QA: 29, BH: 22, KW: 30, OM: 23, IE: 22, BE: 16 };
  function ibanValid(s) {
    const iban = s.replace(/\s/g, "").toUpperCase();
    if (iban.length < 15 || !/^[A-Z]{2}\d{2}/.test(iban)) return false;
    const expected = IBAN_LENGTHS[iban.slice(0, 2)];
    if (expected !== undefined && iban.length !== expected) return false;
    if (!/^[A-Z0-9]+$/.test(iban)) return false;
    const rearranged = iban.slice(4) + iban.slice(0, 4);
    let rem = 0;                                     // mod-97 piece by piece (no BigInt needed)
    for (const c of rearranged) {
      const v = parseInt(c, 36).toString();
      for (const ch of v) rem = (rem * 10 + +ch) % 97;
    }
    return rem === 1;
  }

  function pkMobileValid(s) {
    let d = digitsOnly(s);
    if (d.startsWith("0092")) d = "0" + d.slice(4);
    else if (d.startsWith("92") && d.length === 12) d = "0" + d.slice(2);
    return d.length === 11 && d.startsWith("03") && "01234".includes(d[2]);
  }

  const cnicPlausible = (s) => { const d = digitsOnly(s); return d.length === 13 && "1234567".includes(d[0]); };

  function intlPhoneValid(s) {                     // + country code (not +92), 8 to 15 digits
    const t = s.trim(), d = digitsOnly(t);
    return t.startsWith("+") && !d.startsWith("92") && d.length >= 8 && d.length <= 15;
  }

  // ---------------- detector ----------------
  const tokensOf = (text) => text.toLowerCase().replaceAll("a/c", "ac").match(/[a-z]+/g) || [];

  function strictRule(cat, text, posKw) {
    switch (cat) {
      case "EMAIL": return true;
      case "IBAN": return ibanValid(text);
      case "PHONE": return pkMobileValid(text) || (intlPhoneValid(text) && posKw);
      case "CNIC": return cnicPlausible(text);
      case "CARD": return luhnValid(text);
      default: return posKw;      // BANK_ACCOUNT, OTP need a keyword nearby
    }
  }

  function subBox(w, start, end) {
    const n = Math.max(w.text.length, 1);
    const x0 = w.x + Math.trunc(w.w * start / n);
    const x1 = w.x + Math.floor(w.w * end / n + 0.5);
    return [x0, w.y, Math.max(x1 - x0, 1), w.h];
  }

  function union(boxes) {
    const x0 = Math.min(...boxes.map((b) => b[0])), y0 = Math.min(...boxes.map((b) => b[1]));
    const x1 = Math.max(...boxes.map((b) => b[0] + b[2])), y1 = Math.max(...boxes.map((b) => b[1] + b[3]));
    return [x0, y0, x1 - x0, y1 - y0];
  }

  /** words: [{text, x, y, w, h, line}] -> candidates (same fields as the Python Candidate) */
  function detect(inputWords) {
    const words = inputWords.slice().sort((a, b) => a.line - b.line || a.x - b.x);
    const lines = new Map();
    words.forEach((w, gi) => { if (!lines.has(w.line)) lines.set(w.line, []); lines.get(w.line).push(gi); });
    const allTokens = words.map((w) => tokensOf(w.text));
    const nb = KW.context_before, na = KW.context_after;
    const negSet = new Set(KW.negative);
    const results = [];

    for (const [lineId, gidx] of [...lines.entries()].sort((a, b) => a[0] - b[0])) {
      const spans = [];
      let pos = 0;
      for (const gi of gidx) {
        const t = words[gi].text;
        spans.push([pos, pos + t.length, gi]);
        pos += t.length + 1;
      }
      const lineText = gidx.map((gi) => words[gi].text).join(" ");

      const raw = [];
      for (const [cat, pat] of PATTERNS) {
        pat.lastIndex = 0;
        for (const m of lineText.matchAll(pat)) {
          const s = m.index, e = m.index + m[0].length;
          const nDig = digitsOnly(m[0]).length;
          if (cat === "CARD" && (nDig < 13 || nDig > 19)) continue;
          if (cat === "PHONE" && m[0].startsWith("+") && (nDig < 8 || nDig > 15)) continue;
          if (cat === "BANK_ACCOUNT" && (nDig < 10 || nDig > 20)) continue;
          if (cat === "IBAN" && m[0].replace(/\s/g, "").length < 15) continue;
          const covered = spans.filter(([ws, we]) => ws < e && we > s);
          if (!covered.length) continue;
          const g0 = covered[0][2], g1 = covered[covered.length - 1][2];
          const startsLine = g0 === gidx[0];
          const minLine = startsLine ? lineId - 1 : lineId;
          const before = [], glued = [], after = [];
          for (let gi = Math.max(0, g0 - nb); gi < g0; gi++)
            if (words[gi].line >= minLine && words[gi].line <= lineId) before.push(...allTokens[gi]);
          for (const [ws, we] of covered) {
            glued.push(...tokensOf(lineText.slice(ws, Math.max(ws, s))));
            glued.push(...tokensOf(lineText.slice(Math.min(we, e), we)));
          }
          for (let gi = g1 + 1; gi < Math.min(words.length, g1 + 1 + na); gi++)
            if (words[gi].line === lineId) after.push(...allTokens[gi]);
          // a 3-digit number is only a code right after CVV / CVC
          if (cat === "OTP" && nDig === 3 && ![...glued, ...before.slice(-2)].some((t) => CVV_WORDS.has(t))) continue;
          const context = [...before, ...glued, ...after];
          const ctxSet = new Set(context);
          const posKw = KW.positive[cat].some((k) => ctxSet.has(k));
          const negKw = [...ctxSet].some((k) => negSet.has(k));
          const boxes = covered.map(([ws, we, gi]) => subBox(words[gi], Math.max(s, ws) - ws, Math.min(e, we) - ws));
          raw.push({ category: cat, text: m[0], line: lineId, char_start: s, char_end: e,
                     word_start: g0, word_end: g1, bbox: union(boxes),
                     rule_valid: strictRule(cat, m[0], posKw), context, pos_kw: posKw, neg_kw: negKw,
                     masked: MASKED.test(lineText.slice(Math.max(0, s - 8), s)),
                     score: null, sensitive: null, risk: BASE_RISK[cat] });
        }
      }
      // same ordering as Python: longest, rule-valid, keyword, priority (stable sort)
      raw.sort((a, b) => ((b.char_end - b.char_start) - (a.char_end - a.char_start)) ||
        (+b.rule_valid - +a.rule_valid) || (+b.pos_kw - +a.pos_kw) || (PRIORITY[a.category] - PRIORITY[b.category]));
      const taken = [];
      for (const c of raw) {
        if (taken.some(([s, e]) => c.char_start < e && c.char_end > s)) continue;
        taken.push([c.char_start, c.char_end]);
        results.push(c);
      }
    }
    results.sort((a, b) => a.line - b.line || a.char_start - b.char_start);
    return results;
  }

  // ---------------- features + model ----------------
  function featurize(c) {
    const f = CATEGORIES.map((cat) => (c.category === cat ? 1 : 0));
    const digits = digitsOnly(c.text), nd = digits.length;
    const local = c.category === "EMAIL" ? c.text.split("@")[0].trim().toLowerCase() : "";
    f.push(c.rule_valid ? 1 : 0, c.pos_kw ? 1 : 0, c.neg_kw ? 1 : 0, (c.pos_kw && !c.neg_kw) ? 1 : 0,
           Math.min(nd, 24) / 24, /[ -]/.test(c.text) ? 1 : 0,
           KW.role_email_locals.includes(local) ? 1 : 0,
           (nd === 4 && digits === c.text && +digits >= 1950 && +digits <= 2035) ? 1 : 0,
           c.masked ? 1 : 0,
           (c.category === "PHONE" && c.text.startsWith("+") && !digits.startsWith("92")) ? 1 : 0);
    for (const [a, b] of LENGTH_GROUPS) f.push(c.category !== "EMAIL" && nd >= a && nd <= b ? 1 : 0);
    const ctx = new Set(c.context);
    for (const t of MODEL.vocab) f.push(ctx.has(t) ? 1 : 0);
    return f;
  }

  function applyModel(cands) {
    for (const c of cands) {
      const f = featurize(c);
      let z = MODEL.intercept;
      for (let i = 0; i < f.length; i++) z += MODEL.coef[i] * f[i];
      c.score = 1 / (1 + Math.exp(-z));
      c.sensitive = c.score >= MODEL.threshold;
      if (!c.sensitive) c.risk = "low";
      else if (c.risk === "high" || c.score >= 0.9) c.risk = "high";
      else c.risk = "medium";
    }
    return cands;
  }

  // ---------------- OCR helpers (same as core/ocr.py) ----------------
  const CONFUSABLE = { O: "0", o: "0", Q: "0", D: "0", "@": "0", l: "1", I: "1", "|": "1", S: "5", B: "8" };
  function fixDigits(token) {
    const digits = (token.match(/\d/g) || []).length;
    const letters = (token.match(/[A-Za-z]/g) || []).length;
    if (digits >= 4 && digits / token.length >= 0.6 && letters <= 2 && !token.includes("."))
      return [...token].map((ch) => CONFUSABLE[ch] || ch).join("");
    return token;
  }

  function groupLines(words) {
    if (!words.length) return words;
    const hs = words.map((w) => w.h).sort((a, b) => a - b);
    const mid = hs.length >> 1;
    const mh = hs.length % 2 ? hs[mid] : (hs[mid - 1] + hs[mid]) / 2;
    words.sort((a, b) => (a.y + a.h / 2) - (b.y + b.h / 2));
    let line = 0, cur = words[0].y + words[0].h / 2;
    for (const w of words) {
      const c = w.y + w.h / 2;
      if (Math.abs(c - cur) > 0.6 * mh) { line++; cur = c; }
      w.line = line;
    }
    return words;
  }

  function mask(text) {
    if (text.includes("@")) {
      const [local, domain] = text.split("@");
      return local.slice(0, 2) + "•".repeat(Math.max(1, local.length - 2)) + "@" + domain;
    }
    const keep = text.length <= 8 ? 2 : 4;
    return text.slice(0, keep) + "•".repeat(Math.max(1, text.length - keep - 2)) + text.slice(-2);
  }

  const api = { init, detect, featurize, applyModel, fixDigits, groupLines, mask, tokensOf,
                luhnValid, ibanValid, pkMobileValid, cnicPlausible, CATEGORIES };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.ShareSafe = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
