# Final QA checklist

Run this on the finished English, not on the Chinese. Each item is pass/fail; fix every
fail before returning text to the user. For a long section, run G1–G4 first (they catch
~70% of the damage) and then the rest.

---

## G. Gate (must pass every time)

- [ ] **G1 — No sentence over 35 words; mean ≤ 22.** Count: split on `[.!?]` and `word count`.
      Any sentence over 30 gets split at its `and`, `which`, or semicolon.
- [ ] **G2 — No banned opener.** Search for: `In order to`, `It is worth noting`, `It can be
      seen`, `With the rapid development`, `As we all know`, `Obviously`, `Firstly`,
      `Above all`, `Aiming at`, `In this paper, we mainly`.
- [ ] **G3 — No `which/that` chain.** More than one relative pronoun in a sentence = split.
- [ ] **G4 — Chinese punctuation and full-width characters gone.** Search `[，。；：（）【】《》“”‘’]`
      and `\u3000`, and `的` / any leftover CJK.
- [ ] **G5 — No untranslated term or pinyin** left in the text (spot-check the last paragraph,
      where attention decays).

## L. Language

- [ ] Articles: every singular countable noun has `a/an/the` or a determiner.
      Check abstract nouns used bare (`accuracy improves` ✓, `the accuracy improves` ✓,
      `accuracy of the model improves` ✓).
- [ ] `a` vs `an` before vowel sounds (`an FP8 unit`, `a unified datapath`, `an 8-bit`).
- [ ] Subject–verb agreement, especially with `data`, `array`, `design`.
- [ ] No run-on comma splices: `..., the design achieves` → `..., and the design achieves`
      or a period.
- [ ] Tense follows the table in `SKILL.md §Pass 5`; no drift within a paragraph.
- [ ] Compounds hyphenated only when attributive (`low-precision weights` / `weights are low precision`).
- [ ] Number + unit spacing (`45 nm`, `2.3×`, `3.2%`, `1.1 V`, `8 KB`).
- [ ] `×` not `x`; en dash for ranges (`1.4×–2.1×`); minus sign `−` in math.

## T. Terminology

- [ ] One concept = one English term across the whole text. Build the list first; grep each.
      Common offenders: bitwidth/bit width, precision/accuracy, throughput/performance,
      latency/delay, energy/power, buffer/scratchpad, PE/processing element.
- [ ] Every acronym expanded at first use, then acronym only; no re-expansion later.
- [ ] Acronyms defined in the abstract are re-defined at first use in the body (unless the
      venue forbids it).
- [ ] Standard field terms used, not dictionary glosses (see `terminology.md §Traps`).
- [ ] Cited work described with its authors' own terminology.

## C. Claims and evidence

- [ ] Every performance adjective is backed by a number in the same sentence or the next.
- [ ] Every percentage states its baseline (`12% lower than [7]`).
- [ ] `up to` used exactly where the maximum, not the mean, is reported.
- [ ] No new claim, number, baseline, or citation that is absent from the Chinese source.
- [ ] Hedging matches evidence tier (`simulation shows` vs `measurements show`).
- [ ] No absolute claim (`always`, `guarantees`, `solves`) unless literally demonstrated.
- [ ] Limitations stated by the author are still present in English.

## S. Structure

- [ ] Abstract follows the 5 moves and ends on a number.
- [ ] Each paragraph has a claim as its first sentence; reading only the first sentences
      yields the argument in order.
- [ ] Contributions are parallel, verb-first, 3–4 items, no duplication of the abstract.
- [ ] Evaluation states the setup before the first number; baselines named and normalized.
- [ ] Every figure and table is referenced in the text before it appears.
- [ ] Conclusion adds no new claim and does not copy the abstract verbatim.

## F. Fluency read (do this last, aloud)

- [ ] Read the first 100 words. Any sentence that needs a second pass gets rewritten.
- [ ] Delete the first sentence of each paragraph; if the paragraph still makes sense, the
      first sentence was filler.
- [ ] Replace every `Moreover/Furthermore/Additionally` beyond one per paragraph.
- [ ] Check for `the ... of the ... of the ...` — restructure with a verb.
- [ ] Ensure two consecutive sentences do not start with the same word (except deliberate
      parallelism).

---

## Scoring rubric (use when reviewing someone else's translation)

| Dimension | 0 | 1 | 2 |
|---|---|---|---|
| Accuracy | meaning changed or dropped | faithful, some drift | faithful, nothing added |
| Terminology | wrong field terms | correct but inconsistent | correct and consistent |
| Sentence craft | translationese throughout | mixed | claim-first, short |
| Evidence | numbers missing/altered | present, weak framing | number + baseline + cost |
| Register | reads like a report | acceptable | reads like a DAC paper |

≥ 8/10: submittable after proofreading. 5–7: another pass. ≤ 4: retranslate from the
claim skeleton, do not patch sentences.

## Last-resort repairs

| Symptom | Repair |
|---|---|
| Sentence still long after splitting | move the qualifier into a parenthetical or a separate sentence with `This …` |
| Cannot find the subject | the Chinese hid it; decide who acts (we / the design / the format) |
| Two ideas compete in one sentence | keep the mechanism, move the benefit to the next sentence |
| Sounds like a manual | add the *why* (`because …`), remove the *how-to* detail |
| Reviewer says "unclear motivation" | rewrite P1–P2 of the intro around one number |
| Reviewer says "incremental" | move the insight sentence (P3) to the end of the abstract |
