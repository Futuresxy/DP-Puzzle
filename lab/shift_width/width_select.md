# Alignment Shifter Bitwidth Selection (`dp_top`: Stage-3 = 27 bit, Stage-6 = 36 bit)

> 论文前置初稿（English + 中文双语版）。对应插图：`figures/out/s3_s6_width_sweep.pdf`（IEEEtran 10 pt 矢量 PDF，`496.8 × 169.9 pt`，已嵌入 Nimbus Roman / TeX 数学字体）与 `figures/out/s3_s6_width_sweep.png`。

![Two-Stage Alignment Shifter Bitwidth Sweep](figures/out/s3_s6_width_sweep.png)

---

## English Version (Paper Draft)

### Alignment Shifter Bitwidth Selection

To eliminate over-provisioning in the two-stage fixed-point alignment datapath while matching commercial Tensor Core numerical fidelity, we determine the minimum shifter widths for Stage-3 (local intra-group alignment) and Stage-6 (global inter-group and accumulator alignment) through a two-stage decoupled sweep against an NVIDIA B200 (`sm_100a`) GPU executing native fused $A \cdot B + C$ instructions (`tcgen05`, `enable_input_d=1`). Both our RTL design (`dp_top`, $K_{\text{FP16}}=16$) and the B200 baseline are evaluated on the same unified benchmark suite (`dataset_v1`, 308,500 dot products across 11 supported formats), which combines real Qwen3-8B prefill activations/weights with categorized stress buckets (`normals`, `subnormals`, `cancel`, `swamping`, `wide_scale`, plus `zeros`, `infinities`, and `nans`). Each output is compared against a 256-bit MPFR exact sum rounded-to-nearest-even (RNE) to FP32. We adopt a strict non-degrading parity criterion: integer dot products (`int8`) must be bit-exact (0 mismatch), special-value compliance must match or exceed B200, and across every format and numeric test bucket, the worst-case difference in faithful-rounding hit rate ($\text{Hit@1ULP}$, together with $\text{Hit@4ULP}$ tail verification) must satisfy $\min \Delta\text{Hit@1ULP} \ge 0.0\%$.

Because our microarchitecture structurally decouples truncation points across format families, we select the two shifter widths sequentially:

1. **Stage-3 Local Shifter Width (Non-FP4 Float Formats):** Non-FP4 floating-point formats (TF32, FP16, BF16, MXFP8, and MXFP6) undergo their primary alignment truncation in Stage-3, whereas FP4 formats bypass the Stage-3 shifters via lossless fixed-coordinate integer reduction. Sweeping the Stage-3 shifter width from 25 to 30 bits without extra Stage-6 zero-padding (and confirming identical thresholds under a wide 37-bit Stage-6 control) yields Fig. X(a). At 25 and 26 bits, worst-bucket $\Delta\text{Hit@1ULP}$ degrades to $-5.17\%$ and $-1.23\%$ (dominated by `fp16/subnormals` and `mxfp8`), respectively. At **27 bits** (`I2 F25`, retaining 25 fractional bits), all 65 non-FP4 buckets achieve non-degrading parity ($\min \Delta\text{Hit@1ULP} = +0.00\%$), with real-model `real_qwen3_8b` accuracy reaching 99.88%–100.00% (vs. 99.07%–99.85% on B200). This independently corroborates the 25-fractional-bit internal accumulation precision reported for Blackwell Tensor Cores.
2. **Stage-6 Bidirectional Shifter Width (MXFP4 / NVFP4 Formats):** Since MXFP4 and NVFP4 are accumulated losslessly inside each 16-element group through Stage-5 (14-bit exact integer group sum for MXFP4 and 22-bit exact scaled product for NVFP4), their alignment truncation occurs exclusively in Stage-6. Fixing Stage-3 at 27 bits (group magnitude `U30`) and sweeping the Stage-6 bidirectional shifter from its zero-padding floor of 30 bits up to 41 bits produces Fig. X(b). Starting from $-0.53\%$ at 30 bits (`mxfp4/subnormals` and `mxfp4/wide_scale`), the worst-bucket deficit narrows monotonically and reaches strict parity ($\min \Delta\text{Hit@1ULP} = +0.00\%$) at **36 bits** (signed Stage-6 leaf width 37 bits, retaining `I1 F35`—35 fractional bits, or 12 guard bits beyond FP32—for both MXFP4 and NVFP4), beyond which accuracy completely saturates.

Accordingly, we select **27 bits for Stage-3 (`F=25`)** and **36 bits for Stage-6 (`F=35`)**, achieving full B200-equivalent floating-point accuracy across all numeric buckets while reducing Stage-3 by 1 bit and Stage-6/7/8 datapaths by 3 bits compared to the initial `28 / 39`-bit baseline.

#### Figure Caption (LaTeX Ready)
> **Fig. X.** Two-stage alignment shifter bitwidth sweep against NVIDIA B200 (native fused $A \cdot B + C$) using 256-bit MPFR as golden reference, reporting worst-bucket $\Delta\text{Hit@1ULP}$ across all precision and category test buckets. (a) Stage-3 local shifter width for non-FP4 float formats (TF32, FP16, BF16, MXFP8, MXFP6) without extra Stage-6 padding; **27 bit** (`F=25`) achieves non-degrading parity ($\ge 0.0\%$). (b) Stage-6 bidirectional shifter width for MXFP4 and NVFP4 with Stage-3 fixed at 27 bit; **36 bit** (`F=35`) achieves non-degrading parity ($\ge 0.0\%$) across all numeric buckets.

---

## 中文版本（论文前置初稿）

### 两级移位对齐位宽选择

为在保证浮点计算精度达到商用张量核同等级水平的同时避免两级定点对齐通路的面积与功耗冗余，我们在统一多精度测试数据集（`dataset_v1`，覆盖 11 种支持格式共 308,500 笔点积，包含 Qwen3-8B 真实 Prefill 激活/权重切片及 `normals`、`subnormals`、`cancel`、`swamping`、`wide_scale`、`zeros`、`infinities`、`nans` 分桶）上，以 **256-bit MPFR 精确点积和 RNE 到 FP32** 为数学真值，与 **NVIDIA B200 (`sm_100a`) 原生融合 $A \cdot B + C$ 指令（`tcgen05`, `enable_input_d=1`）** 实测结果开展两阶段解耦扫描。我们采用严格的**不低于 B200 精度**判据：整数点积（`int8`）逐位精确（0 mismatch），特殊值合规率不低于 B200，且在所有格式与数值分桶上，最紧分桶的忠实舍入命中率差值均需满足 $\min \Delta\text{Hit@1ULP} \ge 0.0\%$（同时校验 `Hit@4ULP` 尾部收敛不低于 B200）。

基于本微架构中不同格式截断位置的天然解耦特性，两级移位器位宽按两阶段依次确定：

1. **第一级 S3 局部移位器位宽（非 FP4 浮点格式）**：非 FP4 浮点格式（TF32、FP16、BF16、MXFP8、MXFP6）的主要移位截断发生在 S3，而 FP4 格式在 S3 走无损固定坐标路径、旁路局部移位器。在 S6 不额外补零的最小宽度条件下（并用 37-bit 宽 S6 对照组验证解耦性）扫描 S3 移位器位宽 25–30 bit，结果如图 X(a) 所示：25 bit 与 26 bit 时最紧分桶 $\Delta\text{Hit@1ULP}$ 分别落后 B200 达 $-5.17\%$ 与 $-1.23\%$（瓶颈位于 `fp16/subnormals` 与 `mxfp8`）；当保留 **27 bit 移位器（`I2 F25`，保留 25 位小数）** 时，全部 65 个非 FP4 测试桶一次性达到不低于 B200 的精度（$\min \Delta\text{Hit@1ULP} = +0.00\%$），真实模型 `real_qwen3_8b` 命中率达 99.88%–100.00%（B200 为 99.07%–99.85%），同时也实测印证了既有逆向工程关于 B200 内部保留 25 位小数精度的结论。
2. **第二级 S6 双向移位器位宽（MXFP4 / NVFP4 格式）**：MXFP4 与 NVFP4 在 S3–S5 组内阶段均为无损精确累加（MXFP4 保留精确 14-bit 组整数和，NVFP4 保留精确 22-bit 缩放乘积），移位截断仅发生在 S6 跨组与 `C` 的全局对齐阶段。固定 S3 为 27 bit（组输出幅值 `U30`），将 S6 双向移位器从零补零起点 30 bit 扫描至 41 bit，结果如图 X(b) 所示：30 bit 时最紧分桶落后 $-0.53\%$（`mxfp4/subnormals` 与 `mxfp4/wide_scale`），随位宽增大单调收敛，在 **36 bit 双向移位器（有符号叶 37 bit，MXFP4 与 NVFP4 均统一保留 `I1 F35`，即 35 位小数、相对 FP32 保留 12 位保护位）** 处首次实现全部数值分桶不低于 B200（$\min \Delta\text{Hit@1ULP} = +0.00\%$），继续加宽后精度完全饱和。

综上，本设计最终选取 **S3 = 27 bit（`F=25`）** 与 **S6 = 36 bit（`F=35`）** 作为两级移位对齐宽度，在所有数值测试桶上均达到不低于 B200 的浮点计算精度，同时相比初始 `28 / 39` bit 配置分别缩减 S3 1 bit 与 S6/S7/S8 后端通路 3 bit。

---

## Key Quantitative Summary Tables

### Table 1: Stage-3 Shifter Width Sweep (Non-FP4 Float Formats, Zero-Pad Stage-6)

| Stage-3 Width (`F`) | Stage-6 Shifter / CSA | Non-FP4 Pass | Worst-Bucket $\Delta\text{Hit@1ULP}$ | `fp16/qwen3` (B200: 99.08%) | `fp16/subnorm` (B200: 92.00%) | `mxfp8_e4m3/norm` (B200: 97.85%) |
| :---: | :---: | :---: | :--- | :---: | :---: | :---: |
| 25 (`F=23`) | 28 bit / 32 bit | 51 / 65 | `-5.17%` (`fp16/subnormals`) | 98.83% | 86.83% | 95.85% |
| 26 (`F=24`) | 29 bit / 33 bit | 59 / 65 | `-1.23%` (`fp16/subnormals`) | 99.60% | 90.77% | 97.57% |
| **27 (`F=25`)** | **30 bit / 34 bit** | **65 / 65** | **`+0.00%`** | **99.88%** | **94.13%** | **98.57%** |
| 28 (`F=26`) | 31 bit / 35 bit | 65 / 65 | `+0.00%` | 99.96% | 95.47% | 99.15% |
| 29 (`F=27`) | 32 bit / 36 bit | 65 / 65 | `+0.00%` | 99.99% | 96.27% | 99.55% |
| 30 (`F=28`) | 33 bit / 37 bit | 65 / 65 | `+0.00%` | 100.00% | 96.83% | 99.82% |

### Table 2: Stage-6 Bidirectional Shifter Width Sweep (MXFP4 / NVFP4, Fixed Stage-3 = 27 bit)

| Stage-6 Shifter (`F`) | Stage-6 Leaf / CSA | Worst-Bucket $\Delta\text{Hit@1ULP}$ | `mxfp4/subnorm` (B200: 99.33%) | `mxfp4/wide_scale` (B200: 99.93%) | `nvfp4/subnorm` (B200: 99.80%) |
| :---: | :---: | :--- | :---: | :---: | :---: |
| 30 bit (`F=29`) | 31 bit / 34 bit | `-0.53%` (`mxfp4/subnormals`) | 98.80% | 99.77% | 99.90% |
| 31 bit (`F=30`) | 32 bit / 35 bit | `-0.37%` (`mxfp4/subnormals`) | 98.97% | 99.90% | 99.90% |
| 32 bit (`F=31`) | 33 bit / 36 bit | `-0.27%` (`mxfp4/subnormals`) | 99.07% | 99.90% | 99.90% |
| 33 bit (`F=32`) | 34 bit / 37 bit | `-0.20%` (`mxfp4/subnormals`) | 99.13% | 99.90% | 99.90% |
| 34 bit (`F=33`) | 35 bit / 38 bit | `-0.03%` (`mxfp4/wide_scale`) | 99.37% | 99.90% | 99.90% |
| 35 bit (`F=34`) | 36 bit / 39 bit | `-0.03%` (`mxfp4/wide_scale`) | 99.40% | 99.90% | 99.90% |
| **36 bit (`F=35`)** | **37 bit / 40 bit** | **`+0.00%`** | **99.50%** | **99.93%** | **99.90%** |
| 37 bit (`F=36`) | 38 bit / 41 bit | `+0.00%` | 99.53% | 99.93% | 99.90% |
| 39 bit (`F=38`) | 40 bit / 43 bit | `+0.00%` | 99.63% | 99.93% | 99.90% |
