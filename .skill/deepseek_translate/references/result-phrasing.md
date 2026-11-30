# Result phrasing library

Sentence frames actually used in DAC/ICCAD/ISCA/TCAD results sections, in this folder's
corpus. Pick the frame by the rhetorical job, then fill with your own numbers. Do not stack
two frames in one sentence.

Vocabulary set: `X` = your design, `Y` = baseline, `M` = metric, `D` = dataset/benchmark,
`A` = overhead/area, `N` = magnitude.

---

## 1. Headline claim (abstract, intro teaser, first paragraph of evaluation)

**F1 — speedup + efficiency in one line**
```
X achieves an average N× speedup and M× better energy efficiency than Y, without loss in accuracy.
▸ BitMoD achieves 2.2× speedup and 2.31× better energy efficiency compared to the
  baseline FP16 accelerator, without loss in accuracy.
```
Use in the abstract's last sentence; reuse the same numbers in the conclusion.

**F2 — per-area / per-watt claim**
```
X exhibits up to N× higher M than Y.
▸ Compared to the FP-FP engine, FIGNA exhibits up to 14.3× higher TOPS/mm².
```
`up to` only if it is the maximum; otherwise give the average in parentheses.

**F3 — tradeoff in one line**
```
X reaches an n% lower A and an N× higher B, while achieving comparable C.
▸ reaching a 51% lower memory footprint and 4× higher effective training throughput,
  while achieving comparable energy efficiency.
```

**F4 — Pareto claim**
```
The Pareto-optimal N-bit point achieves A and B.
▸ The Pareto-optimal 16-bit LNS point achieves 1.8 TOPS/mm² and 1.8 TOPS/W.
```
Never call your own design Pareto-optimal without showing the frontier.

## 2. Comparison against prior art

**F5 — reduction triplet (hardware resources)**
```
Compared with Y, X reduces LUT, FF, and DSP usage by a%, b%, and c%, respectively.
▸ XtraMAC reduces LUT, FF, and DSP usage by 30.0%, 47.9%, and 50.0% compared with
  state-of-the-art FPGA baselines.
```
`respectively` only for ≤ 3 items and only when the order is unambiguous.

**F6 — relative to a named design**
```
Relative to Y, X reduces A usage by n%.
▸ Relative to TATAA, XtraMAC reduces LUT usage by 59.7%.
```
Stronger than "compared with" when the baseline is the strongest prior work.

**F7 — average over several baselines**
```
Compared to SOTA A and B, X achieves an average speedup of N× and M×, respectively.
```

**F8 — range across implementations**
```
Overall, X reduces A and B by n%–m% compared to the baseline Y.
▸ the integer-based MAC reduces PE area and power by 51%–89% compared to the FP-FP PE.
```
Use an en dash, and state what the range spans (formats, layers, benchmarks).

**F9 — equal-cost comparison**
```
At the same area, X delivers N× higher M than Y.
▸ At iso-area, MX-MAC delivers 2.1× higher throughput than the FP16 array.
```
`iso-area`, `iso-throughput`, `iso-energy` are expected framings in this community.

## 3. Accuracy and quality

**F10 — accuracy preserved**
```
X improves M by n% with m% accuracy loss on D.
▸ improves throughput by 1.6× with 0.3% accuracy loss on Llama-3-8B.
```
The accuracy delta belongs in the same sentence as the hardware gain; separating them reads
as concealment.

**F11 — accuracy improved at equal cost**
```
X matches the accuracy of Y while using only Z.
▸ MX-MAC matches the FP32 accuracy of the baseline while using only 4-bit operands.
```

**F12 — perplexity reporting**
```
Table N reports M on D with recipe R (lower is better).
▸ Table 3 reports the post-training quantization results on WikiText in terms of
  perplexity (lower is better) with round-to-nearest quantization.
```
Always name the dataset and the recipe; perplexity is not comparable across datasets.

## 4. Ablation

**F13 — mechanism attribution**
```
Removing A lowers M by n%, confirming that A, not B, is responsible for C.
▸ Removing the shared exponent raises perplexity by 0.8, confirming that the group
  exponent, not the wider mantissa, preserves accuracy.
```
State the counterfactual, not just "the ablation validates the design".

**F14 — cumulative ablation**
```
Applying A alone yields n%; adding B raises this to m%.
```

**F15 — overhead of a mechanism**
```
A incurs only n% area overhead in B.
▸ stochastic rounding incurs only 0.63% area overhead in the dot-product unit.
```
`incurs` is the standard verb for overheads; `overhead` never takes `cost`.

## 5. Sensitivity and scaling

**F16 — monotonic trend**
```
M increases with A from n to m, and saturates beyond m.
▸ throughput scales with bandwidth from 800 GB/s to 2000 GB/s and saturates beyond it.
```
Use `saturates` when the gain stops being proportional; that is the interesting finding.

**F17 — granularity trend**
```
X consistently outperforms Y at G granularity, and the benefit is more pronounced at N-bit precision.
▸ BitMoD consistently outperforms asymmetric integer quantization at per-group
  granularity, and the benefits are more pronounced at 3-bit precision.
```

**F18 — two regimes**
```
A is compute-bound while B is memory-bound, so X benefits A and Y benefits B.
▸ Prefill is compute-bound, while decoding is memory-bound; the two phases therefore
  need different hardware.
```
This framing is what turns a sensitivity plot into an architectural claim.

## 6. Setup and fairness

**F19 — evaluation protocol**
```
We evaluate X on D under the S setting using T.
▸ we evaluate three benchmarks under the zero-shot setting using LM-Evaluation-Harness.
```

**F20 — fairness statement**
```
For a fair comparison, all implementations use identical I and operate with an II of N.
▸ For a fair comparison, all implementations use identical interface configurations and
  operate with an initiation interval of 1.
```
One fairness sentence per table is expected; reviewers look for it.

**F21 — normalization**
```
All results are normalized to N nm; energy is measured post-layout at 1 GHz, 0.8 V.
```

## 7. Explanation (the paragraph that makes it a contribution)

**F22 — why the numbers look like this**
```
The gain comes from A rather than B: <mechanism sentence>. This explains why the
advantage grows with N.
```

**F23 — cost accounting**
```
This strategy avoids A, reducing B. However, it comes at the expense of C.
▸ This strategy avoids separate BF16 logic, reducing area. However, it comes at the
  expense of spatial parallelism.
```

**F24 — bridging to prior work**
```
Our result is consistent with [7], which reported M; the difference is that X removes
the assumption of A.
```

---

## Do / don't

| Do | Don't |
|---|---|
| name the baseline in every comparison | "compared with the baseline" |
| state the technology/voltage/frequency once per table | mix 45 nm and 28 nm numbers in one sentence |
| give average and maximum when they differ | report only `up to` |
| quantify the accuracy cost next to the speed gain | bury accuracy in a later section |
| use `achieves`, `delivers`, `reduces`, `improves` | `obtains a good performance`, `has a better effect` |
| say `we observe that …`, `this suggests that …` | `it is obvious that …` |

## Number formatting

| Case | Write |
|---|---|
| multiplier | `2.3×` (not `2.3x`, not `2.3 times`) |
| percentage | `38%` (no space), `38% lower`, `by 38%` |
| range | `1.4×–2.1×`, `4–8 bit` |
| mean with max | `1.7× on average (up to 2.3×)` |
| area | `0.021 mm²`, `3.2% area overhead` |
| energy | `0.45 pJ/op`, `2.19× higher TOPS/W` |
| process | `28 nm CMOS`, `TSMC 28 nm`, `SS 0.72 V/125 °C corner` |
| frequency | `1 GHz`, `300 MHz` |
| counts | `8K MACs`, `64 PEs`, `4,096 elements` |
