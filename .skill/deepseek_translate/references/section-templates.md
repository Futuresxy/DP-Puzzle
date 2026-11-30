# Section templates

Fill-in structures for the sections Chinese authors most often have to translate. Percentages
are of the section's length. Every frame below is taken from or modeled on the papers in this
folder (DAC/ICCAD/ISCA/TCAD).

---

## 1. Title

Shape: `<System> : <mechanism/benefit>` or `<Name>: A <category> for <task> with <property>`.

| Pattern | Example |
|---|---|
| Name + category | `XtraMAC: An Efficient MAC Architecture for Mixed-Precision LLM Inference on FPGA` |
| Name + verb phrase | `FIGNA: Integer Unit-Based Accelerator Design for FP-INT GEMM` |
| Claim + category | `A Multi-Mode 8K-MAC HW-Utilization-Aware Neural Processing Unit` |
| Effect first | `Energy-Proportional Transprecision Computing with a Multiformat FPU` |

Rules: 10–16 words; no colon twice; every acronym expanded in the abstract, not the title;
no `Research on`, `Study of`, `Design and Implementation of`.

## 2. Abstract — 150–200 words, 5 moves

| Move | Share | Job | Frame |
|---|---|---|---|
| M1 Context | 15% | workload + why it matters | `<Workload> is now <trend>, and <metric> is dominated by <X>.` |
| M2 Problem | 20% | the specific bottleneck | `However, <X> scales with <Y>, so <Z> becomes the bottleneck.` |
| M3 Gap | 20% | why existing fixes fail | `Prior designs <approach>, but <limitation>.` |
| M4 Proposal | 30% | name + mechanism (one sentence each) | `We present <Name>, <category> that <mechanism>. <Name> <second mechanism>.` |
| M5 Evidence | 15% | quantified result + scope | `On <N benchmarks>, <Name> achieves <number> over <baseline> at <cost>.` |

Skeleton:

```
<Workload> demands <metric>, yet <bottleneck> limits <outcome>.
<Technique> alleviates this by <mechanism>, but <side effect>.
We present <Name>, a <category> that <key idea>.
<Name> <mechanism 1> and <mechanism 2>, which <joint benefit>.
Across <benchmarks/models>, <Name> improves <metric> by <number> over <baseline>,
with <overhead> overhead.
```

Hard rules: no citations, no `In this paper` more than once, no forward references to
sections, at most one acronym newly defined per sentence, final sentence must contain a
number.

Annotations on a real abstract from this folder (FlexBlock, DAC):

```
When training DNNs, expensive floating point units are used ...            ← M1 context
To reduce the burden ..., the community has explored BFP.                  ← M1b technique
The BFP format lets a group share an exponent, which reduces footprint ... ← mechanism
However, existing BFP accelerators target a specific precision, making
them less versatile.                                                       ← M3 gap
In this paper, we present FlexBlock, a DNN training accelerator with
three BFP modes ...                                                        ← M4
By configuring FlexBlock to a lower BFP precision, the number of MACs
increases by up to 4× ... compared to 16-bit mode.                         ← M5
We evaluate ... on CIFAR, ImageNet and WMT14. As a result, ...             ← M5b setup+result
```

## 3. Introduction — 5 paragraphs, 800–1000 words (conference)

| ¶ | Job | Length | Opens with | Must contain |
|---|---|---|---|---|
| P1 | Workload and its cost | 120 w | a number or a trend sentence | one quantitative demand (`... dominates 70% of latency`) |
| P2 | Why current hardware fails | 180 w | `However,` | mechanism-level reason, not "performance is low" |
| P3 | The insight | 100 w | `We observe that` / `Our key insight is` | one falsifiable sentence |
| P4 | What we built | 150 w | `We present <Name>` | components, no numbers yet |
| P5 | Contributions + results | 200 w | `Our contributions are:` | 3–4 bullets + one results teaser |

P2 is where translated papers fail: `However, the performance is not good enough` says
nothing. Replace with the mechanism:

```
✗ However, the existing accelerators have the problem of low utilization.
✓ However, a fixed 16-bit datapath wastes 75% of the multiplier when the layer needs only
  4-bit weights, so utilization falls below 30% on the same array.
```

P3 insight must be a claim a reviewer could disprove:

```
✓ Our key insight is that one exponent can serve a whole 32-element group without
  measurable accuracy loss, provided the mantissa is widened by one bit.
✗ We have a novel insight that microscaling is promising.
```

## 4. Contributions — 3–4 bullets

Shape: **verb + what + how + benefit**. Parallel grammar; each bullet ≤ 25 words; no
bullet repeats another's verb.

```
• We propose <Name>, a <category> that <mechanism>, enabling <benefit> at <cost>.
• We design <component>, which <mechanism>, so that <quantified property>.
• We build <implementation/ISA/mapping>, allowing <capability> without <overhead>.
• We demonstrate <result> across <scope>, showing <generalization>.
```

Anti-patterns: `This paper mainly studies ...`; `A novel and efficient ... is proposed,
which has important significance`; bullets of unequal grammatical form; a bullet that is a
table of contents (`We first introduce ... then ...`).

## 5. Background / motivation

- Define notation before use; one equation per concept, no equation without a sentence
  explaining what the reader should learn from it.
- End every subsection with the constraint it imposes on the design:
  `This 8-bit exponent bound rules out per-tensor scaling for FP4.`

## 6. Design / methodology

Order: **overview → component → component → integration → cost**.
- Open with a 3-sentence overview naming the components in the order presented.
- One paragraph per component: what it replaces, what it adds, what it costs.
- Every design choice needs a *because* clause: `We serialize the shift-and-add because the
  area of a parallel tree exceeds the 0.02 mm² budget.`
- State the invariants the design maintains (`the exponent is never renormalized, so ...`).
- Close with a complexity or resource table sentence, not a summary.

## 7. Evaluation — the section reviewers read first

Fixed order; never reorder:

1. **Setup** (80 w): technology, frequency, area, voltage, simulator, RTL/silicon, baselines
   by name and version, benchmarks and their sizes, accuracy metric.
2. **Headline result** (100 w): the one number from the abstract, reproduced with its figure.
3. **Ablation** (150 w): remove each mechanism, quantify its contribution.
4. **Sensitivity** (120 w): precision, group size, sequence length, batch, model size.
5. **Comparison** (150 w): table against prior art, normalized to the same technology.
6. **Analysis** (100 w): *why* the numbers are what they are — this is where a paper stops
   being a report and becomes a contribution.

Frames:

```
We implement <Name> in <Verilog>, synthesize it in <28 nm CMOS> at <1.0 V>, and compare
against <baseline> normalized to the same technology.
On <four LLMs> ..., <Name> reduces <metric> by <X> with <Y> accuracy loss.
Removing <component> lowers <metric> by <Z>, confirming that <claim>.
<Name> scales to <condition>; beyond <threshold>, <bottleneck> returns.
```

Rules: one claim per figure; every table caption states the comparison basis ("normalized
to 28 nm"); never report a speedup without the area or energy at which it was obtained.

## 8. Discussion / limitations

Keep what the Chinese draft says, in English, without apology:

```
✗ Although our design still has some shortcomings, it has certain reference value.
✓ <Name> assumes a fixed group size; layers whose dynamic range spans more than 2^8 would
  need per-group rescaling, which we leave to future work.
```

## 9. Conclusion — 80–120 words, 4 sentences

1. Restate the problem (1 sentence, new wording — not a copy of the abstract).
2. Restate the mechanism (1 sentence).
3. Restate the headline number (1 sentence, may repeat the abstract's number).
4. Scope or next step (1 sentence). No new claims, no new citations, no `In this paper`.

## 10. Related work

Group by *approach*, not by paper. Each group: `A line of work <does X> [1], [4], [9].`
then one sentence on what the group cannot do, then how you differ. Do not summarize each
paper individually; do not end with "therefore our work is better".

## 11. Figure and table captions

- Noun phrase, sentence case, period at the end.
- State what is compared and on what basis: `Fig. 7: Energy per MAC across precisions,
  normalized to FP16.`
- Define every symbol and abbreviation appearing in the figure.

## 12. Response to reviewers (rebuttal)

Structure every item as: **thank → agree/restate the concern → what changed → where**.
```
We thank R2 for pointing out that <concern>.
We agree that <restatement of the concern in neutral terms>.
We have added <experiment/text> showing <result> (Section V-C, Fig. 9).
```
Never `The reviewer is wrong`; use `We clarify that ...`. Never promise work not done.

## 13. Journal adaptation (TCAD / TVLSI / JSSC)

Differences from the conference version:
- Abstract grows to 200–250 words; add one sentence of scope.
- Introduction gains a paragraph of prior-art taxonomy.
- Add a design-space exploration subsection and a technology-scaling table.
- Every claim that was "we believe" must become measured or explicitly analytical.
- JSSC adds measurement methodology: die photo, supply, temperature, process corner.
