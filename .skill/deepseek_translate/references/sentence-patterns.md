# Chinese construction → English pattern

The rewrite engine. Find the Chinese cue, take the pattern, then adjust to the paper's
terminology. `✗` is the literal translation (wrong or wooden); `✓` is what a DAC/ICCAD
reviewer expects. Patterns marked ★ are the highest-frequency ones in this corpus.

---

## A. Claiming and proposing

**A1. ★ 针对…问题，本文提出…**
```
✗ Aiming at the problem of huge memory access overhead, this paper proposes ...
✓ LLM inference is memory-bound: each decoded token streams all weights from DRAM.
  To cut this traffic, we propose MX-MAC, a ...
✓ To address the memory-bound nature of LLM decoding, we propose ...
```
Rule: name the *mechanism* of the problem, not "the problem of X". Then one sentence per
element: problem, then proposal. `Aiming at` does not exist in English.

**A2. ★ 本文提出了一种…方法/架构/单元**
```
✗ This paper proposes a method of ... 
✓ We present <Name>, a <category> that <distinguishing clause>.
✓ We propose a <category> that <mechanism>.
```
Give the name in the same sentence, set in italics (`\textit{}`) on first use. Do not write
`a new method` — the novelty is shown by the mechanism, not the adjective.

**A3. 首次 / 据我们所知**
```
✗ This is the first time to propose ...
✓ To our knowledge, this is the first work to <verb> ...
✓ We are the first to exploit <X> for <Y>.   (only if you will defend it)
```

**A4. 旨在 / 目标是**
```
✗ The goal of this paper aims to ...
✓ This work targets <X>.
✓ <Name> is designed to <verb>.
```

**A5. 主要贡献如下**
```
✗ The main contributions of this paper are as follows:
✓ Our contributions are:
✓ This paper makes three contributions.
```
Then verb-first, parallel bullets — see `section-templates.md §4`.

**A6. 创新点在于**
```
✗ The innovation point lies in ...
✓ The key idea is to <verb> ... 
✓ What distinguishes <Name> from prior designs is <X>.
```

## B. Mechanism and causality

**B1. ★ 通过…实现 / 借助…**
```
✗ Through sharing the exponent, the storage overhead is reduced.
✓ Sharing one exponent per group reduces the storage overhead.
✓ The design reduces storage overhead by sharing one exponent per group.
```
English prefers the mechanism as subject or as a `by`-phrase, not `through` + abstract noun.

**B2. ★ 由于…，因此…**
```
✗ Because the FPU lacks a dedicated FP-INT unit, therefore the performance is low.
✓ The FPU has no dedicated FP-INT unit, so the INT weights must be dequantized first.
✓ Because INT weights must be dequantized before the MAC, the memory savings do not
  translate into speedup.
```
Only one causal connective per sentence. `Because … therefore` is a Chinese calque.

**B3. ★ 从而 / 进而 / 使得**
```
✗ ..., thereby the throughput is improved.
✓ ..., which improves throughput.
✓ ..., raising throughput to 2.3× that of the baseline.
✓ The shared exponent frees mantissa bits, enabling a finer mantissa for the same width.
```
`thereby` takes a gerund (`thereby improving`) or an agentless noun phrase; it never
starts a finite clause.

**B4. 利用…特性**
```
✗ utilize the characteristic that weights are sparse
✓ exploit weight sparsity
✓ This design exploits the observation that ...
```
`utilize` → `use` or `exploit`; `characteristic` → the property itself.

**B5. 具体而言 / 具体地**
```
✗ Specifically speaking, ...
✓ Specifically, ...
✓ In practice, ...
```
Use at most once per page.

**B6. 我们注意到 / 观察到**
```
✗ We notice that ...
✓ We observe that ...   (measurement / profiling)
✓ Figure 6 shows that ...  (data)
✓ This suggests that ...   (inference)
```
"Notice" implies casual perception; "observe" implies measurement.

**B7. 为此 / 为了解决该问题**
```
✗ For this, ...
✓ To this end, we ...
✓ To remove this bottleneck, ...
```

**B8. 也就是说 / 即**
```
✗ That is to say, ...
✓ That is, ... 
✓ In other words, ...
✓ i.e., ...   (only inside parentheses)
```

## C. Comparison and evaluation

**C1. ★ 与…相比，本文方法在…上提升了 X%**
```
✗ Compared with ..., this method improves X% on ...
✓ Compared with BitFusion, MX-MAC improves energy efficiency by 2.3×.
✓ MX-MAC achieves 2.3× higher energy efficiency than BitFusion.
✓ Relative to the FPU baseline, area drops by 38% at iso-throughput.
```
Do not stack two comparatives (`higher ... more than`). State the metric, the direction,
the magnitude, then the baseline — in that order.

**C2. ★ 实验结果表明**
```
✗ The experimental results show that ...
✓ Experiments show that ...
✓ Evaluation on four LLMs shows that ...
✓ Measured on a 28 nm prototype, ...   (silicon)
✓ Cycle-accurate simulation shows ...
```
"Experimental results show" is not wrong but is the single most common filler in translated
papers; replacing it with the *setup* increases credibility.

**C3. 显著 / 大幅 / 明显**
```
✗ significantly greatly improves
✓ reduces energy by 41%
✓ improves throughput by up to 2.3×
```
If you have no number, use `substantially` once and then stop. Never two intensifiers.

**C4. 取得了良好的效果**
```
✗ achieves good effects
✓ achieves 1.8× speedup with no accuracy loss
```
This phrase is usually deletable — the number is the effect.

**C5. 相比传统方法具有明显优势**
```
✗ has obvious advantages over traditional methods
✓ outperforms conventional fixed-precision MACs by 1.6× on average
```

**C6. 在…方面**
```
✗ in the aspect of energy efficiency
✓ in terms of energy efficiency
✓ for energy efficiency
```

**C7. 满足…需求 / 难以满足**
```
✗ cannot satisfy the requirement of real-time inference
✓ cannot meet the latency target of real-time inference
✓ falls short of the 10 ms latency budget
```

**C8. 存在…问题 / 面临挑战**
```
✗ has the problem of ...
✓ suffers from ...
✓ is limited by ...
✓ X remains challenging because ...
```

## D. Structure and signposting

**D1. 如图 X 所示**
```
✗ As shown in the Figure X, ...
✓ Figure X shows ...
✓ As Figure X shows, ...
```
Never `the Figure`; never start with `As shown in` when the figure is the subject.

**D2. 首先…其次…最后**
```
✗ Firstly ... Secondly ... At last ...
✓ First, ... Second, ... Finally, ...
```
Match the count: `First/Second` for two, `First/Second/Third` for three, else use a list.
Never `At last` for 最后.

**D3. 一方面…另一方面**
```
✗ On the one hand ..., on the other hand ...
✓ The design trades area for energy: ... 
✓ Two effects compete: ... 
```
Keep `on the one hand` only for genuine contrast of the *same* quantity.

**D4. 此外 / 另外 / 不仅如此**
```
✗ Besides, ...   (overused)
✓ In addition, ... / Beyond <X>, ... / <Name> also ...
```
Vary; `Besides` as a sentence opener reads conversational.

**D5. 综上所述 / 总而言之**
```
✗ Above all, ...
✓ In summary, ...
✓ Overall, ...
```
`Above all` means "most importantly", not "in conclusion".

**D6. 由此可见 / 因此**
```
✗ From this we can see that ...
✓ Therefore, ... / As a result, ... / Hence, ...
```

**D7. 值得注意的是**
```
✗ It is worth noting that ...
✓ Notably, ... 
✓ More importantly, ...
```
Or delete; if it were not worth noting, it would not be in the paper.

**D8. 本文将…分别介绍**
```
✗ In this paper, we respectively introduce ...
✓ Section III describes the datapath; Section IV evaluates it.
```

## E. Translationese repair

These appear in already-English text that was written in Chinese first. Search for them.

| Smell | Fix |
|---|---|
| `the ... of the ... of the ...` | restructure with a verb |
| `which ... which ... which ...` | split into sentences |
| `It is ... that ...` cleft overuse | direct statement |
| `carry out / conduct + noun` | use the verb: `carry out an analysis` → `analyze` |
| `make + noun` | `make an improvement` → `improve` |
| `has a ... effect on` | `affects` |
| `is able to` | `can` |
| `due to the fact that` | `because` |
| `in the case when` | `when` |
| `a large number of` | `many` / a number |
| `so as to` | `to` |
| `based on the above analysis` | (delete) |
| `the proposed method` (repeated) | `the design` / the method's name |
| `respectively` after a long list | restructure as a table |
| `and so on` / `etc.` in a list | finish the list |
| `this phenomenon` | name the phenomenon |
| `more and more` | `increasingly` / a number |
| `play a role` | say what it does |

## F. Chinese rhetorical forms

| Form | Handling |
|---|---|
| 四字格 (e.g. 高效可靠, 低功耗高能效) | delete, or convert to one measurable property |
| 排比 (three parallel clauses) | keep at most two, as a list |
| 设问 (rhetorical question) | convert to a statement |
| 引用式开头 (随着…的飞速发展) | delete; start from the workload or the number |
| 递进式结论 (…具有广阔的应用前景) | delete unless the paper demonstrates it |
| 谦虚式 (本文仅做初步探索) | keep the limitation, drop the self-deprecation: `We leave X to future work` |
| 绝对化 (完全解决了, 彻底消除) | `eliminates the need for ...` only if literally true; else `reduces` |

## G. Numbers, tables, and captions

**G1. 提升 / 降低 X%**
```
✗ improves 30%      (ambiguous: relative or absolute?)
✓ improves by 30%        (relative change)
✓ improves from 62% to 81%   (absolute change)
✓ is 1.3× higher
```

**G2. 分别**
```
✗ achieve 1.5×, 2.1× and 1.8× respectively for A, B and C
✓ achieves 1.5×, 2.1×, and 1.8× on A, B, and C, respectively   (short only)
```
With more than three items, or with units, use a table.

**G3. 最高可达 / 平均**
```
✓ by up to 2.3× (average 1.7×) across five benchmarks
```

**G4. 图题 / 表题**
```
✗ Fig. 3. The architecture of the proposed design is shown.
✓ Fig. 3. Architecture of the proposed MX-MAC unit.
✓ TABLE I  Comparison with prior precision-scalable MACs
```

**G5. 符号与变量**
```
✗ The value of E is shared by the group.
✓ A group shares one exponent E.
```
Put the symbol in math mode; do not start a sentence with a symbol.
