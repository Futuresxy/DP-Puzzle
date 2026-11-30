# Style rules — the English a DAC/ICCAD reviewer expects

Distilled from the corpus in this folder (DAC, ICCAD, ISCA, TCAD, ISSCC papers) plus the
conventions enforced by IEEE/ACM reviewers. Read this when a translated sentence is
grammatical but still "sounds Chinese".

## 1. The sentence is the unit of translation

Chinese academic writing optimizes for **balanced clauses**; English technical writing
optimizes for **information order**. Consequences:

- One sentence = one assertion. If you need "and" twice, split.
- Put the new information last. Put the known information first (given–new order).
- Keep the subject and verb within the first 8 words. A reviewer who loses the verb
  re-reads the sentence, and re-reading is how papers get rejected.

```
✗ Based on the revised microscaling format, which shares exponents across a group of
  elements and therefore reduces the storage overhead of the exponent field, a
  multi-precision MAC unit that can support FP8 and FP4 is proposed in this paper.
✓ The revised microscaling format shares one exponent per group, which shrinks the
  exponent field. Based on this format, we propose a multi-precision MAC unit that
  supports both FP8 and FP4.
```

## 2. Sentence budget

| Measure | Target |
|---|---|
| Mean words / sentence | 18–22 |
| Hard ceiling | 30 |
| Max subordinate clauses per sentence | 2 |
| Max `which/that` per sentence | 1 |
| Max nouns in a premodifier chain | 3 (`low-precision MAC array`, not `low precision multiply accumulate array design`) |
| Sentences per paragraph | 4–7 |

Test: read the sentence aloud. If you run out of breath before the verb, split it.

## 3. Delete nominalizations

Chinese packs actions into nouns (`…的实现`, `…的提升`, `…的优化`). English prefers verbs.

| Chinese | Literal translation (wrong) | Verb-driven (right) |
|---|---|---|
| 对该单元进行了优化 | carried out an optimization of the unit | we optimize the unit |
| 实现了能效的提升 | realized an improvement of energy efficiency | improves energy efficiency |
| 对数据流进行了分析 | conducted an analysis of the dataflow | we analyze the dataflow |
| 完成了对…的验证 | completed the verification of | we verify |
| 具有低功耗的特点 | has the characteristic of low power | is low-power |
| 得到了广泛的应用 | has obtained wide application | is widely used |

Keep a nominalization only when it is a real term of art: *quantization*, *scheduling*,
*placement*, *verification*, *simulation*.

## 4. Banned or over-used constructions

| Avoid | Use instead |
|---|---|
| In order to | To |
| It is worth noting that | (delete) |
| It can be seen that | (delete, or `Figure 3 shows`) |
| With the rapid development of | (delete, start with the workload) |
| As we all know / Obviously | (delete) |
| plays an important role in | is central to / enables |
| has a great influence on | affects |
| is of great significance | matters because … |
| not only … but also | two sentences |
| On the one hand … on the other hand | two sentences, or `First … Second …` |
| In this paper, we mainly study | We study / We propose |
| extensive experiments | experiments on N benchmarks |
| achieve good performance | achieves X at Y |
| the reasons are as follows: | (delete the signpost) |
| respectively (misplaced) | put values adjacent to their labels |

## 5. Voice and person

- **First person plural** for author actions is standard and preferred in this community:
  `We propose`, `We implement`, `We observe`.
- Avoid `we` for generic truths: `We can see that the array is memory-bound` →
  `The array is memory-bound`.
- Passive is fine for procedures (`The design was synthesized in 28 nm`) but never
  hides who claims what.
- Do not alternate `this paper` / `this work` / `the proposed design` for the same
  referent inside one section; pick one per section.

## 6. Articles, number, and countability

Chinese has no articles; this produces the most visible errors.

| Wrong | Right |
|---|---|
| a energy-efficient accelerator | an energy-efficient accelerator |
| the Figure 4 shows | Figure 4 shows |
| in the Section III | in Section III |
| with 45nm technology | in 45 nm CMOS technology |
| has 2.3x speedup | achieves a 2.3× speedup |
| researches on | research on |
| equipments / informations / softwares | equipment / information / software |
| literatures | prior work / the literature |
| datas | data (plural in this field: `the data show`) |

## 7. Compound modifiers and units

- Hyphenate a compound only when it precedes the noun: `low-precision weights` but
  `the weights are low precision`; `area-efficient design`; `bit-serial arithmetic`.
- Never hyphenate established terms: `floating point unit`, `multiply-accumulate`.
- Space number and unit: `45 nm`, `1.1 V`, `2 GHz`, `8 KB`, `1.2 TOPS/W`, `3.2%`,
  `2.3×`, `10⁻⁶`. Exceptions: `%` and `°` take no space in IEEE style.
- Use `×` for multipliers, not `x`. Use en dash for ranges: `1.4×–2.1×`, `4–8 bit`.
- Thousands separators only from 10,000: `8,192` is fine for powers of two, `10 000` … prefer
  `10K`.

## 8. Paragraph architecture

Each paragraph = **topic sentence + support + consequence**. The topic sentence states the
claim, not the topic:

```
✗ This section describes the MAC unit.          (topic)
✓ The MAC unit reuses one multiplier across four precisions.  (claim)
```

Common Chinese patterns and their English rebuilds:

| Chinese structure | English structure |
|---|---|
| 总—分—总 (state, enumerate, restate) | claim → 2–4 supports → consequence (drop the restatement) |
| 背景铺垫很长, 结论在最后 | invert: conclusion first, then justification |
| 列举 with 首先/其次/最后 | `First, … Second, … Finally, …` (max 3; otherwise a list) |
| 对比 with 相比之下 | start the sentence with `In contrast,` and name the baseline |

## 9. Cohesion without connectives

Chinese uses explicit connectives (因此, 此外, 从而); English tolerates implicit links.
Prefer, in order: (1) repeat a key noun, (2) pronoun, (3) `this + noun` (`this sharing`),
(4) a connective. Overusing `Moreover/Furthermore/Additionally` is a translation tell —
one per paragraph is plenty.

## 10. Hedging and strength

Match the claim to the evidence; reviewers punish mismatch more than modesty.

| Evidence | Allowed claim |
|---|---|
| Measured on 3 models | `reduces ... by up to 2.1× on three LLMs` |
| Measured on 1 model | `reduces ... by 2.1× on Llama-3-8B` (no generalization) |
| Analytical model only | `analysis indicates ...`, `is projected to` |
| Simulation only | `cycle-accurate simulation shows ...` |
| Silicon | `measurements show ...` |

Never: `proves`, `guarantees`, `always`, `solves the problem of`, `the first` (unless you
have checked the literature and will defend it in rebuttal).

## 11. Numbers in prose

- Round consistently: `2.3×` not `2.31×` when comparing magnitudes; keep two significant
  digits for percentages.
- Always give the denominator/baseline for a percentage: `12% lower energy than Eyeriss`.
- Avoid bare "significantly": either give the test/effect or say `substantially` with a number.
- Spell out numbers below ten at sentence start; numerals elsewhere (`4-bit`, `8 PEs`).

## 12. Figures, tables, equations, citations

- `Figure 4 shows …`, `Table II lists …`, `Equation (3) gives …` — sentence case, no "the".
- Captions are noun phrases, not sentences: `Fig. 5: Datapath of the proposed MX-MAC.`
- `as shown in Fig. 5` — no comma before `in`.
- Citation placement: `BitFusion [2] fuses …` or `… fusion [2]`; never start a sentence
  with a citation number.
- Do not write `[2] proposed`; write `The authors of [2] proposed` or `BitFusion [2]`.

## 13. Terminology discipline

- First use: full term + acronym in parentheses, then acronym only.
- One concept, one term, whole paper. Keep a private term list while translating.
- Do not use a term the cited paper does not use when describing that paper.

## 14. Register by venue

| Venue type | What changes |
|---|---|
| DAC / ICCAD (4–6 pages) | No tutorial material; every paragraph earns its space; results in the intro |
| ISCA / MICRO / HPCA | More architectural insight per sentence; mechanism description is expected |
| ISSCC / JSSC | Measurement-first; technology, area, supply, and comparison table dominate |
| TCAD / TVLSI (journal) | One extra context sentence per move; fuller related work; explicit assumptions |

## 15. The 60-second self-audit

Read only the first sentence of each paragraph. If those sentences alone do not tell the
paper's story in order (problem → gap → idea → evidence), the paragraphing is wrong, not
the English.
