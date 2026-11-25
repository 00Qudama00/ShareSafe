"""Python <-> JavaScript parity: the extension must make exactly the same decisions as the desktop app."""
import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from core.classifier import SensitivityModel
from core.detector import KW, Word, detect, words_from_lines
from core.ocr import fix_digits, group_lines

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")


def _mask(text):  # same as desktop.app.mask (imported lazily to avoid needing PySide6 here)
    from desktop.app import mask
    return mask(text)


def test_js_matches_python():
    from ml.generate_dataset import open_jsonl
    with open_jsonl(ROOT / "data" / "synthetic.jsonl.gz") as f:
        docs = [json.loads(l) for l in f]
    others = [d for d in docs if d["split"] != "train"]
    sample = others[:: max(1, len(others) // 1500)][:1500]          # spread over all styles, incl. held-out
    word_lists = [words_from_lines(d["lines"]) for d in sample]
    with open_jsonl(ROOT / "data" / "ocr_train.jsonl.gz") as f:        # real OCR output: messy words
        for i, line in enumerate(f):
            if i >= 300:
                break
            word_lists.append([Word(t, x, y, w, h, ln) for t, x, y, w, h, ln in json.loads(line)["words"]])
    rnd = random.Random(3)
    tokens = ["Q@312-7196683", "34871-7748364-@", "ali@gmail.com", "PK26HABB7207547354864390", "Order",
              "0300-1234567", "ali.khan@gmail.com", "482913", "S2OO", "l234O5"]
    loose = [Word(f"w{i}", rnd.randint(0, 500), rnd.randint(0, 400), 40, rnd.randint(14, 22), 0) for i in range(60)]

    model = json.loads((ROOT / "models" / "classifier.json").read_text(encoding="utf-8"))
    job = {"keywords": KW, "model": model, "tokens": tokens,
           "docs": [[w.__dict__ for w in ws] for ws in word_lists],
           "loose_words": [w.__dict__ for w in loose]}
    res = subprocess.run(["node", str(ROOT / "extension-source" / "tools" / "parity-runner.js")],
                         input=json.dumps(job), capture_output=True, text=True, encoding="utf-8", check=True)
    js = json.loads(res.stdout)

    m = SensitivityModel()
    n_cands = 0
    for ws, js_cands in zip(word_lists, js["docs"]):
        py = m.apply(detect(ws), 0, 0)
        assert len(py) == len(js_cands)
        for p, j in zip(py, js_cands):
            n_cands += 1
            assert (p.category, p.text, list(p.bbox), p.rule_valid, p.context, p.masked, p.sensitive, p.risk) == \
                   (j["category"], j["text"], j["bbox"], j["rule_valid"], j["context"], j["masked"],
                    j["sensitive"], j["risk"])
            assert abs(p.score - j["score"]) < 1e-9
    assert n_cands > 5000

    assert js["fix_digits"] == [fix_digits(t) for t in tokens]
    assert js["mask"] == [_mask(t) for t in tokens]
    py_lines = [[w.text, w.line] for w in group_lines([Word(**w.__dict__) for w in loose])]
    assert js["lines"] == py_lines
