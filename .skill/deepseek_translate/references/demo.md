# Worked example — one abstract, all seven passes

A realistic Chinese abstract in this folder's field, translated with the protocol. Reproduce
this level of restructuring, not word-level substitution.

## Input (中文原稿, 6 句, 一个自然段)

> 随着大语言模型在端侧设备的广泛部署，推理阶段的权重访存开销成为制约能效的关键瓶颈。现有低精度格式虽然能够降低存储占用，但在 4 位精度下动态范围不足，导致量化误差显著增大。针对这一问题，本文提出了一种基于微缩放格式的多精度乘加单元 MX-MAC。该单元在每 32 个元素构成的组内共享一个 8 位指数，并通过复用同一个乘法器支持 FP8 与 FP4 两种格式，从而在不增加面积开销的前提下扩大了有效动态范围。此外，我们设计了一种分段对齐的累加通路，将规格化与舍入延迟到组内求和之后，进一步降低了关键路径延迟。我们在 28 nm CMOS 工艺下完成了 RTL 实现，工作频率为 1 GHz。实验结果表明，与基准的 FP16 阵列相比，本文设计在 Llama-3-8B 上的能效提升了 2.3 倍，面积开销仅增加 3.2%，且在 WikiText 数据集上的困惑度损失小于 0.1。

## Pass 1 — skeleton

| Slot | Content found |
|---|---|
| Problem | LLM inference on edge devices is dominated by weight streaming |
| Gap | low-precision formats cut footprint, but FP4 lacks dynamic range → quantization error |
| Idea | microscaling-based multi-precision MAC (MX-MAC) |
| Mechanism | one 8-bit exponent per 32-element group + one multiplier shared by FP8/FP4; deferred normalization in a segmented alignment datapath |
| Evidence | 28 nm RTL at 1 GHz; 2.3× energy efficiency vs FP16 array on Llama-3-8B; 3.2% area overhead; < 0.1 perplexity loss on WikiText |
| Implication | none stated — do not invent one |

## Pass 2–3 — segmentation and restructuring

| 中文 | Becomes | Decision |
|---|---|---|
| 随着…广泛部署，…成为关键瓶颈 | sentence 1 | delete 随着…; make the workload the subject, the cost the predicate |
| 现有格式虽然…但…，导致… | sentence 2 | keep the concession, split the `导致` result into a clause with a verb (`inflates`) |
| 针对这一问题，本文提出… | sentence 3 | name first: `We present MX-MAC, a … unit built on …` |
| 该单元在组内共享指数，并通过复用乘法器支持…，从而… | sentence 4 | two mechanisms in one sentence (they are joint), benefit last |
| 此外，我们设计了…，将…延迟到…之后，进一步降低… | sentence 5 | drop 此外; the mechanism is the subject, the effect is the participle |
| 我们在 28 nm 下完成 RTL 实现，工作频率 1 GHz | sentence 6 | one sentence, no `工作频率为` |
| 实验结果表明，与…相比，…提升…，面积仅增加…，且… | sentence 7 | setup omitted (in a paper it is a separate sentence); comparison frame F10 |

Six Chinese sentences → seven English sentences: the third split (mechanism 1 / mechanism 2)
is deliberate, because a single English sentence with three mechanisms loses the reader.

## Output

> Deploying LLMs on edge devices makes weight streaming the dominant energy cost of
> inference. Low-precision formats shrink the weight footprint, but at 4-bit precision the
> reduced dynamic range inflates the quantization error. We present MX-MAC, a
> multi-precision MAC unit built on the microscaling format. MX-MAC shares one 8-bit
> exponent across each 32-element group and reuses a single multiplier for FP8 and FP4,
> which widens the effective dynamic range at no area cost. A segmented alignment datapath
> defers normalization and rounding until after the group sum, shortening the critical path.
> We implement MX-MAC in RTL and synthesize it in 28 nm CMOS at 1 GHz. Compared with an FP16
> array, MX-MAC improves energy efficiency by 2.3× on Llama-3-8B at a 3.2% area overhead,
> with less than 0.1 perplexity loss on WikiText.

## Gate results

| Check | Value |
|---|---|
| Sentences | 7 |
| Words | 130 |
| Mean length | 18.6 words |
| Maximum | 28 words |
| Banned openers | none |
| Relative-clause chains | none |
| Residual CJK / full-width punctuation | none |
| Every result quantified with baseline | yes (last sentence) |

## What was deliberately **not** done

- No `This paper proposes a novel and efficient …` — the name and mechanism carry the novelty.
- No `significantly` — replaced by `2.3×` and `3.2%`.
- No `In addition` — the second mechanism is a separate sentence, not a signpost.
- No claim about generality — the source only measured one model, so the English says
  `on Llama-3-8B`, not `across LLMs`.
- No implication sentence — the Chinese had none, and inventing one would be a fabricated claim.
