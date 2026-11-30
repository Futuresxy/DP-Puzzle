#!/usr/bin/env python3
"""QA gate for translated academic English (architecture / IC / LLM papers).

Usage:
    python3 qa.py draft.txt              # report only
    python3 qa.py draft.txt --strict     # exit 1 if any gate fails

Checks: sentence budget, banned openers, relative-clause chains, residual CJK and
full-width punctuation, double spaces, number-unit spacing, x instead of ×,
inconsistent bitwidth spellings, and term-drift candidates.
"""
import re
import sys

BANNED = [
    "in order to", "it is worth noting", "it can be seen", "with the rapid development",
    "as we all know", "obviously", "firstly", "above all", "aiming at",
    "in this paper, we mainly", "carry out an analysis", "conduct an analysis",
    "due to the fact that", "so as to", "in the case when", "plays an important role",
    "has a great influence", "is of great significance", "obtain a good",
    "has achieved good", "etc.", "and so on",
]
WARN_ONLY = ["respectively"]
WEAK = ["very", "greatly", "dramatically", "significantly", "a lot of", "more and more"]
DRIFT = [
    ("bitwidth", ["bit width", "bit-width"]),
    ("throughput", ["through put", "throughoutput"]),
    ("datapath", ["data path", "data-path"]),
    ("baseline", ["base line"]),
    ("dequantization", ["de-quantization", "de quantization"]),
    ("nonlinear", ["non-linear"]),
]

CJK = re.compile(r"[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]")


def sentences(text):
    text = re.sub(r"\s+", " ", text).strip()
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=(?:[A-Z(\[]|\d))", text) if s.strip()]


def main():
    path = sys.argv[1]
    strict = "--strict" in sys.argv
    text = open(path, encoding="utf-8").read()
    body = re.sub(r"\$[^$]*\$", " MATH ", text)
    sents = sentences(body)
    lens = [len(s.split()) for s in sents]
    fails = []

    if lens:
        mean = sum(lens) / len(lens)
        print(f"sentences: {len(sents)}   words: {sum(lens)}")
        print(f"mean: {mean:.1f}   max: {max(lens)}   over-30: {sum(1 for l in lens if l > 30)}")
        if mean > 22:
            fails.append(f"mean sentence length {mean:.1f} > 22")
        for i, l in enumerate(lens):
            if l > 35:
                fails.append(f"sentence {i+1} has {l} words (>35): {sents[i][:70]}...")

    low = text.lower()
    hits = [b for b in BANNED if b in low]
    if hits:
        for h in hits:
            fails.append(f"banned/overused phrase: {h!r}")
    weak = [w for w in WEAK if re.search(rf"\b{re.escape(w)}\b", low)]
    if weak:
        print(f"weak intensifiers (need a number nearby): {', '.join(weak)}")
    for w in WARN_ONLY:
        if re.search(rf"\b{w}\b", low):
            print(f"warning: '{w}' -- allowed only for <=3 items with unambiguous order")

    for i, s in enumerate(sents):
        rel = len(re.findall(r"\b(which|that|where)\b", s))
        if rel > 2:
            fails.append(f"sentence {i+1} has {rel} relative pronouns: {s[:70]}...")
        elif rel == 2:
            print(f"warning: sentence {i+1} has 2 relative pronouns (target <= 1)")

    cjk = CJK.findall(text)
    if cjk:
        fails.append(f"residual CJK/full-width characters: {''.join(dict.fromkeys(cjk))}")

    if re.search(r"[a-z]\.[A-Z]", text):
        fails.append("possible missing space after period")
    if "  " in re.sub(r"\n\s*\n", "\n\n", text):
        fails.append("double spaces")
    if re.search(r"\d+(?:\.\d+)?\s?x\b(?!\w)", low):
        fails.append("use '×' instead of 'x' for multipliers")
    if re.search(r"\d+(?:\.\d+)?(?:nm|mm|GHz|MHz|KB|MB|V|mA|TOPS|pJ|fJ)\b", text):
        fails.append("missing space between number and unit (e.g. '28 nm', '1 GHz')")

    for canonical, variants in DRIFT:
        used = set()
        if re.search(rf"\b{canonical}\b", low):
            used.add(canonical)
        for v in variants:
            if v in low:
                used.add(v)
        if len(used) > 1:
            fails.append(f"inconsistent spelling: {sorted(used)}")

    print("\n--- gate ---")
    if not fails:
        print("PASS")
    else:
        for f in fails:
            print(f"FAIL  {f}")
    if strict and fails:
        sys.exit(1)


if __name__ == "__main__":
    main()
