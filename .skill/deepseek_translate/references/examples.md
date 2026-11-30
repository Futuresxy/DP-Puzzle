# Twelve before/after pairs

Chinese source → literal (wrong) → publication English, with the reason. Use these to
calibrate; they are ordered from abstract to rebuttal.

---

### 1. Abstract opening — 随着…的发展

**中** 随着大语言模型参数规模的不断增长，推理过程中的访存开销已经成为制约系统性能的关键因素。

**✗** With the continuous growth of the parameter scale of large language models, the
memory access overhead in the inference process has become a key factor restricting
system performance.

**✓** LLM inference is now memory-bound: each decoded token streams the entire weight
matrix from DRAM, so parameter count — not arithmetic — sets latency.

**Why** `With the continuous growth of` is a Chinese set piece; English opens on the
mechanism. `parameter scale` → `parameter count`; `restricting` → `sets`.

---

### 2. Abstract — 针对…提出

**中** 针对现有方法在低精度下精度损失严重的问题，本文提出了一种基于微缩放格式的多精度乘加单元。

**✗** Aiming at the problem that existing methods suffer serious accuracy loss at low
precision, this paper proposes a multi-precision MAC unit based on microscaling format.

**✓** At 4-bit precision, conventional MAC units lose more than 2% accuracy. We present
MX-MAC, a multiplier that keeps one 8-bit exponent per 32-element group to preserve
dynamic range at low bitwidth.

**Why** `Aiming at` is not English; `the problem that … suffer … loss` buries the claim.
Name the number, then the design, then the mechanism. `based on` moved into the mechanism
clause instead of dangling after the noun.

---

### 3. Introduction gap — 然而，现有方法难以…

**中** 然而，现有的精度可扩展加速器通常针对单一精度进行优化，难以在多种精度下同时保持高利用率。

**✗** However, existing precision-scalable accelerators usually carry out optimization for
a single precision, and it is difficult for them to keep high utilization under multiple
precisions at the same time.

**✓** However, existing precision-scalable accelerators are tuned for one precision, so
their utilization collapses when the datapath is reconfigured — a 4-bit layer uses only a
quarter of a 16-bit array.

**Why** `carry out optimization for` → `are tuned for`; `it is difficult for them to` →
`collapse`; add the mechanism (`only a quarter`) so the gap is falsifiable.

---

### 4. Insight — 我们发现

**中** 我们发现，同一组内的数据具有相似的动态范围，因此可以共享同一个指数而不引入明显的精度损失。

**✗** We find that the data in the same group have similar dynamic range, therefore they
can share the same exponent without introducing obvious precision loss.

**✓** We observe that values within a 32-element group share a dynamic range, so a single
exponent suffices; widening the mantissa by one bit offsets the quantization error.

**Why** `find` → `observe`; `have similar dynamic range` → `share a dynamic range`; the
`therefore` clause becomes an independent sentence. One causal link per sentence.

---

### 5. Contribution bullet — 本文的主要贡献

**中** 本文提出了一种支持 FP8 和 FP4 的统一数据通路，通过复用乘法器显著降低了面积开销，同时保证了数值精度。

**✗** This paper proposes a unified datapath supporting FP8 and FP4, which significantly
reduces the area overhead through reusing the multiplier while guaranteeing numerical
accuracy.

**✓** We design a unified FP8/FP4 datapath that reuses one multiplier across both formats,
cutting area by 38% with no accuracy loss on OPT-6.7B.

**Why** Verb-first, one `that`, three pieces of information in the order mechanism → cost →
evidence. `significantly` replaced by the number; `guaranteeing` → `with no … loss`.

---

### 6. Method — 通过…实现

**中** 为了降低指数域的开销，我们通过让 32 个元素共享一个 8 位指数的方式实现了指数压缩。

**✗** In order to reduce the overhead of the exponent field, we realize exponent
compression by the way of letting 32 elements share an 8-bit exponent.

**✓** To shrink the exponent field, we let 32 elements share one 8-bit exponent.

**Why** `In order to` → `To`; `realize … by the way of letting` → `we let`. A 17-word
sentence becomes 13 words with the same content. `In order to` is the single most reliable
translation tell.

---

### 7. Method — 具体地

**中** 具体地，该单元首先将权重分解为符号位、指数位和尾数位，然后分别进行处理，最后将结果累加。

**✗** Specifically, the unit first decomposes the weight into sign bit, exponent bit and
mantissa bit, then processes them respectively, and finally accumulates the results.

**✓** The unit splits each weight into sign, exponent, and mantissa, aligns the mantissas,
and accumulates the partial products.

**Why** The Chinese enumerates steps generically; English names the actual operations
(`align`, `accumulate partial products`) — this is the difference between translation and
technical writing. Delete `Specifically` when the sentence is already the detail.

---

### 8. Evaluation setup — 实验设置

**中** 我们在 28 nm CMOS 工艺下实现了该设计，工作频率为 1 GHz，并采用周期精确的仿真器对四个大模型进行了评估。

**✗** We realized the design under 28 nm CMOS process, the working frequency is 1 GHz, and
adopted a cycle accurate simulator to carry out evaluation on four large models.

**✓** We implement the design in 28 nm CMOS and synthesize it at 1 GHz. We evaluate four
LLMs with a cycle-accurate simulator.

**Why** `under … process` → `in … CMOS`; `working frequency` → `at 1 GHz`; `carry out
evaluation on` → `evaluate`; run-on comma splice split in two. Units spaced, `cycle-accurate`
hyphenated.

---

### 9. Results — 相比…提升

**中** 与基准设计相比，本文设计在能效上提升了 2.3 倍，而面积开销仅增加了 3.2%。

**✗** Compared with the baseline design, the design in this paper improves 2.3 times on
energy efficiency, while the area overhead only increases 3.2%.

**✓** MX-MAC delivers 2.3× higher energy efficiency than the FP16 baseline at a 3.2% area
overhead.

**Why** `improves 2.3 times on` → `delivers 2.3× higher … than`; the concession is folded
into an `at … overhead` phrase, which is how DAC papers state a tradeoff in one line.

---

### 10. Ablation — 验证了…的有效性

**中** 消融实验验证了共享指数机制的有效性：去掉该机制后，模型的困惑度上升了 0.8。

**✗** The ablation experiment verified the effectiveness of the shared exponent mechanism:
after removing this mechanism, the perplexity of the model rose by 0.8.

**✓** Removing the shared exponent raises perplexity by 0.8 on Llama-3-8B, confirming that
the group exponent, not the wider mantissa, preserves accuracy.

**Why** `verified the effectiveness` → the experiment itself; the colon list becomes one
sentence with a `confirming that` clause that states *what* was confirmed.

---

### 11. Limitation — 不足之处

**中** 尽管本文方法取得了较好的效果，但仍存在一定的局限性，例如在动态范围跨度极大的层上精度会有所下降。

**✗** Although the method in this paper has achieved good effects, it still has certain
limitations, for example the accuracy will decline somewhat on layers with extremely large
dynamic range span.

**✓** The design degrades on layers whose dynamic range exceeds 2^8, where one group
exponent cannot represent all values; per-group rescaling would be required.

**Why** `has achieved good effects` carries no information; `will decline somewhat` hides
the condition. State the failure mode and the threshold — reviewers respect this.

---

### 12. Rebuttal — 回复审稿人

**中** 感谢审稿人的意见。我们认为该比较是不公平的，因为基线没有在相同工艺下归一化。我们已在文中补充了说明。

**✗** Thank you for the reviewer's comment. We think this comparison is unfair, because the
baseline did not normalize under the same process. We have added explanation in the paper.

**✓** We thank R2 for this comment. We agree that the comparison needs a common basis: the
baseline in [7] is reported in 45 nm. We have normalized both designs to 28 nm and added
the result in Section V-C (Fig. 9), where the advantage persists at 1.9×.

**Why** `unfair` accuses the reviewer; `needs a common basis` agrees while correcting the
record. Always add what changed *and where*, plus the number that settles it.

---

## Recurring edits, in one table

| Chinese habit | Edit |
|---|---|
| 随着…的发展 | delete, open on the mechanism |
| 进行了/实现了 + 名词 | use the verb |
| 显著/大幅/明显 | replace with a number |
| 通过…的方式 | `by` + gerund, or make the mechanism the subject |
| 具体地/也就是说 | delete or `That is` |
| 具有…的特点/优势 | `is` / `offers` + quantified property |
| 一方面…另一方面 | two sentences, or `at the cost of` |
| 综上所述 | `In summary` (conclusion only) |
| 良好的效果 | delete, keep the number |
| 分别 | restructure or table |
| 需要注意的是 | delete or `Note that` |
| 本文将… | `We …` |
