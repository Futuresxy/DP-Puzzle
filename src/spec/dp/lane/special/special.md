> 功能：定义 Lane 解包阶段三种解码原语的特殊值判定、指数/尾数安全钳位以及 A/B 逐元素配对归约逻辑；范围：IEEE 754 乘加特殊值规则及 S0–S1 分类与归约（NaN / ±Inf / ±0 / sNaN）；版本：v2.0.1；修改时间：2026-12-02 11:26:38 +0800；对应代码：[dp_defs.vh](../../../../verilog/parameter/dp_defs.vh)、[dp_decode_th_int.v](../../../../verilog/unpack/dp_decode_th_int.v)、[dp_decode_q_byte.v](../../../../verilog/unpack/dp_decode_q_byte.v)、[dp_decode_e_nibble.v](../../../../verilog/unpack/dp_decode_e_nibble.v)、[dp_lane_unpack.v](../../../../verilog/unpack/dp_lane_unpack.v)、[dp_lane_unpack_q.v](../../../../verilog/unpack/dp_lane_unpack_q.v)、[dp_lane_unpack_e.v](../../../../verilog/unpack/dp_lane_unpack_e.v)。

# Lane 解包阶段特殊值分析与配对归约（Special-Value Decode & Pairing）

本文档说明 S1 解包阶段如何对 11 种输入格式的特殊值（`NaN`、`±Inf`、`±0`、次正规数 Subnormal）进行分类与数值钳位，以及如何在打入 S1 触发器之前完成 **A/B 逐元素配对（Pre-S1 Elementwise Pairing）** 并压缩为统一的 4-bit 特殊值归约向量。

## 0. IEEE 754 浮点乘加的 NaN 和无穷大规则

对于融合乘加 `fma(A, B, C)`，先按操作数类别和符号判断特殊情况。设 `P` 为乘积 `A × B`，其符号为 `sign(A) XOR sign(B)`。下表按优先顺序列出默认异常处理下的结果。[IEEE 754-2019 §5.4.1、§6.1–6.3、§7.2](https://dms-discourse-static.s3.dualstack.us-east-1.amazonaws.com/original/3X/b/7/b7b9c1edaf4019395d2b8315620948e240bf3f8f.pdf#page=53)

加法：只要包含NAN｜ -Inf+Inf 输出就是nan； ±Inf加其他都是本身；
乘法`±0 × ±Inf` 或 `±Inf × ±0` 输出nan；±Infx±Inf 仍是±Inf 符号使用疑惑的符号类型

| 条件 | 输出 | `invalid` |
| --- | --- | --- |
| `A`、`B`、`C` 中任一个为 sNaN | qNaN | 置位 |
| `A × B` 为 `±0 × ±Inf` 或 `±Inf × ±0`，且 `C` 为 qNaN | qNaN | 由实现定义 |
| 其余含 qNaN 的情况 | qNaN | 不置位 |
| `A × B` 为 `±0 × ±Inf` 或 `±Inf × ±0` | qNaN | 置位 |
| `P` 与 `C` 均为无穷大且符号相反 | qNaN | 置位 |
| `P` 为无穷大，`C` 为有限数（含 `±0`）或同号无穷大 | `P` 的无穷大及其符号 | 不置位 |
| `P` 为有限数，`C` 为无穷大 | `C` 的无穷大及其符号 | 不置位 |
| `A`、`B`、`C` 均为有限数 | 计算精确的 `A × B + C`，最后舍入一次。舍入溢出也可能产生 `±Inf` | 不置位 |

表中的无穷大乘积来自 `±Inf` 乘非零有限数或另一个 `±Inf`。例如 `(-Inf) × (-2) + 3` 输出 `+Inf`，`(+Inf) × 2 + (-Inf)` 输出 qNaN。有限数乘积的中间幅值即使超出输出格式范围，也继续参与融合计算，溢出由最终舍入判定。[IEEE 754-2019 §5.4.1、§6.1、§7.4](https://dms-discourse-static.s3.dualstack.us-east-1.amazonaws.com/original/3X/b/7/b7b9c1edaf4019395d2b8315620948e240bf3f8f.pdf#page=54)

本 DP 将这些特殊值规则用于参与点积的元素乘积及加数 `C`。Lane 在同槽检测 `0 × Inf`，Group 和顶层合并各来源的异常标志，并检测跨组或与 `C` 的异号无穷大。S8 先检查 `nan | invalid`，命中即输出固定 FP32 qNaN `0x7FC00000`。其余情况按无穷大符号输出 `0x7F800000` 或 `0xFF800000`，或者使用有限数路径的舍入结果。若某槽发生 `0 × Inf` 且 `C` 为 qNaN，本实现保留该槽的内部 `invalid`。各输入格式能产生的特殊值由后文解码表规定。[Lane 配对](../../../../verilog/unpack/dp_lane_unpack.v#L364) · [全局归约](../../../../verilog/top/common/dp_global_align.v#L60) · [S8 输出选择](../../../../verilog/top/dp_top.v#L645)

---

## 1. 特殊值编码体系

所有常量定义见 [dp_defs.vh](../../../../verilog/parameter/dp_defs.vh)。

### 1.1 元素级分类 `class`（2-bit）与 `signaling`（1-bit）

| 信号 | 编码 / 值 | 语义说明 |
|---|---|---|
| `class[1:0]` | `2'd0` (`DP_CLASS_ZERO`) | 精确零 `±0`（浮点 `exp=0, frac=0`；INT8 数值为 `0`） |
| `class[1:0]` | `2'd1` (`DP_CLASS_FINITE`) | 非零有限数（含正规数 Normal 与次正规数 Subnormal） |
| `class[1:0]` | `2'd2` (`DP_CLASS_INF`) | 无穷大 `±Inf`（仅 TF32 / FP16 / BF16 / MXFP8_E5M2） |
| `class[1:0]` | `2'd3` (`DP_CLASS_NAN`) | 非数 `NaN`（TF32 / FP16 / BF16 / MXFP8_E5M2 / MXFP8_E4M3） |
| `signaling` | `1'b1` | 信号非数（Signaling NaN, sNaN）：为 `NaN` 且尾数最高位 `qbit = 0` |

### 1.2 Lane 级归约输出 `DP_SPECIAL_W`（4-bit）

经过 A/B 逐元素配对归约后，全流水线向后仅传递 4-bit 向量 `DP_SPECIAL_W = {nan, invalid, pos_inf, neg_inf}`（索引 `[3:0]`）。下游 Group / DP-Top 逐级 OR 归约（并叠加 Scale NaN 与 `(+Inf)+(-Inf)`），S8 按 `nan | invalid > pos_inf > neg_inf > finite` 打包输出规范 `qNaN (0x7FC0_0000)` 或 `±Inf`。

> **注**：当前 `dp_top` 无外部 IEEE-754 异常标志端口（`fflags`），`signaling` 触发的 `invalid` 与 `nan` 在 S8 均映射为规范 `qNaN`，保留 `signaling` 旨在保持 IEEE-754 内部异常语义完整。

---

## 2. 三种底层解码原语的特殊值逻辑与数值钳位

### 2.1 `dp_decode_th_int`（TF32 / FP16 / BF16 / INT8）

对应代码：[dp_decode_th_int.v](../../../../verilog/unpack/dp_decode_th_int.v)（按 16-bit half-lane 解码，`ATOM_INDEX = 0/1`，TF32 仅使用 Atom 0）。

| 格式 | `NaN` 判定 | `Inf` 判定 | `Zero` 判定 | `sNaN (signaling)` | 指数钳位（`out_th_exponent`） | 尾数钳位（`out_th_mantissa`） |
|---|---|---|---|---|---|---|
| **TF32 / BF16** | `exp==8'hFF & frac!=0` | `exp==8'hFF & frac==0` | `exp==0 & frac==0` | `is_nan & ~frac[MSB]` | `NaN / Inf / Subnormal / Zero` 全部钳位为 **`1`**（其余透传 `exp_raw`） | `NaN / Inf` 强制清 **`0`**；正常/次正规拼隐含位 `{exp_nz, frac}`（BF16 低对齐 8-bit） |
| **FP16** | `exp==5'h1F & frac!=0` | `exp==5'h1F & frac==0` | `exp==0 & frac==0` | `is_nan & ~frac[9]` | 同上（5-bit 扩展至 8-bit） | `NaN / Inf` 强制清 **`0`**；其余 `{exp_nz, frac[9:0]}`（11-bit） |
| **INT8** | 无 | 无 | `raw_int == 8'h00` | 恒 `0` | 不使用指数路径 | 补码转 8-bit 无符号幅值（保留 `abs(-128) = 128`），`class` 仅区分 `ZERO / FINITE` |

### 2.2 `dp_decode_q_byte`（MXFP8 E4M3/E5M2、MXFP6 E3M2/E2M3）

对应代码：[dp_decode_q_byte.v](../../../../verilog/unpack/dp_decode_q_byte.v)（单字节纯组合解码，统一重偏置至 `DP_Q_BIAS = 15` 的 5-bit 指数与 `U4 (I1F3)` 幅值）。

| 格式 | `NaN` 判定 | `Inf` 判定 | `Zero` 判定 | `sNaN (signaling)` | 指数钳位（`out_exponent`） | 幅值钳位（`out_magnitude`） |
|---|---|---|---|---|---|---|
| **MXFP8 E5M2** | `exp==5'h1F & frac!=0` | `exp==5'h1F & frac==0` | `exp==0 & frac==0` | `is_nan & ~in_byte[1]` | `NaN / Inf` 钳位为 **`1`**；`Subnormal/Zero` 取 `1 + offset(0)`；正规取 `exp_raw + 0` | `NaN / Inf` 强制清 **`0`**；其余 `{exp_nz, frac[1:0], 1'b0}` |
| **MXFP8 E4M3** | `exp==4'hF & frac==3'h7`（`0x7F / 0xFF`） | **无 Inf**（恒 `0`） | `exp==0 & frac==0` | 恒 `0`（仅单点 NaN） | `NaN` 钳位为 **`1`**；`Subnormal/Zero` 取 `1 + 8`；正规取 `exp_raw + 8` | `NaN` 强制清 **`0`**；其余 `{exp_nz, frac[2:0]}` |
| **MXFP6 E3M2 / E2M3** | **无 NaN**（恒 `0`） | **无 Inf**（恒 `0`） | `exp==0 & frac==0` | 恒 `0` | `Subnormal/Zero` 取 `1 + offset(12/14)`；正规取 `exp_raw + offset` | 全部 `{exp_nz, frac_aligned}`（无 NaN/Inf 清零） |

### 2.3 `dp_decode_e_nibble`（MXFP4 / NVFP4 / HiF4）

对应代码：[dp_decode_e_nibble.v](../../../../verilog/unpack/dp_decode_e_nibble.v)（单 4-bit Nibble 纯组合解码）。

- **无 `Inf`、无 `NaN`、无 `signaling`**：三种 FP4 元素格式本身不存在无穷大与非数编码（仅在 Group 层由 Block Scale 的 `0xFF / 0x7F` 引入 Scale NaN）。
- **仅存在 `±0` 判定**：当低 3-bit `payload == 3'd0` 时幅值为 `0`、符号由 `in_nibble[3]` 保留，用于精确 `-0.0` 归约。
- 因此 `dp_decode_e_nibble` 仅输出 4-bit `out_magnitude` 与 1-bit `out_sign`，完全不含 `class` 与 `exponent` 逻辑；在全精度/QE 上层 [dp_lane_unpack.v](../../../../verilog/unpack/dp_lane_unpack.v) 中由 `|out_magnitude` 直接合成 `ZERO / FINITE`，而在纯 E 专用 [dp_lane_unpack_e.v](../../../../verilog/unpack/dp_lane_unpack_e.v) 中连 `class` 也彻底省去。

### 2.4 为什么要对 `NaN / Inf / Subnormal / Zero` 做指数与尾数钳位？

1. **`NaN / Inf` 尾数强行清 `0`**：确保乘法器输入为 `0`，既防止无效翻转功耗（操作数隔离），又保证即使下游有限数路径未被旁路也不会向求和树注入垃圾值；
2. **`Subnormal` 指数钳位为 `1`（隐含位 `exp_nz = 0`）**：按 IEEE-754 语义，次正规数的真实指数与最小正规数相同（`1 - bias`），但整数隐含位为 `0`，因此把 `exp_raw == 0` 钳为 `1` 即可与正规数共用完全相同的指数加减与对齐公式，无需独立次正规分支；
3. **`Zero / NaN / Inf` 指数钳位为 `1`**：避免非法极大指数进入 S2 比较路径，配合 `product_active` 掩码确保其彻底不参与 S2 `MAX` 树竞争。

---

## 3. 2-Atom 组合容器对齐（高位补 0 机制）

在全精度/QE 共用的 [dp_lane_unpack.v](../../../../verilog/unpack/dp_lane_unpack.v) 中，每个 32-bit Lane 划分为 2 个 16-bit Atom，组合槽位按最大并行度 E（每 Atom 4 元素）定宽：`DP_UNPACK_ATOM_CLASS_W = 8`、`DP_UNPACK_ATOM_SIGN_W = 4`。

- **T/H**（1 元素/Atom）：有效 `class` 占 `[1:0]`，高 6-bit 补 `0`；
- **Q / INT8**（2 元素/Atom）：有效 `class` 占 `[3:0]`，高 4-bit 补 `0`；
- **E**（4 元素/Atom）：占满 `[7:0]`。

> **零面积开销**：上述补零仅存在于 S0→S1 组合路由，不打入任何触发器；在 Pre-S1 配对归约后全部被综合常量传播消除。

---

## 4. Pre-S1 A/B 逐元素配对与特殊值归约逻辑

配对逻辑位于 [dp_lane_unpack.v](../../../../verilog/unpack/dp_lane_unpack.v)（`g_pair`，覆盖 8 槽并按格式生成 `element_used` 掩码：TF32=1、H=2、Q/INT8=4、E=8）与 [dp_lane_unpack_q.v](../../../../verilog/unpack/dp_lane_unpack_q.v)（固定 4 槽）。

### 4.1 逐元素配对公式（对每个活跃槽位 `i`）

$$\begin{aligned}
\text{product\_negative}[i] &= \text{element\_used}[i] \land (a\_\text{sign}[i] \oplus b\_\text{sign}[i]) \\
\text{product\_active}[i]   &= \text{element\_used}[i] \land (a\_\text{class}[i] == \text{FINITE}) \land (b\_\text{class}[i] == \text{FINITE}) \\
\text{pair\_nan}[i]         &= (a\_\text{class}[i] == \text{NAN}) \lor (b\_\text{class}[i] == \text{NAN}) \\
\text{pair\_inf}[i]         &= (a\_\text{class}[i] == \text{INF}) \lor (b\_\text{class}[i] == \text{INF}) \\
\text{pair\_zero}[i]        &= (a\_\text{class}[i] == \text{ZERO}) \lor (b\_\text{class}[i] == \text{ZERO}) \\
\text{pair\_infinity}[i]    &= \text{element\_used}[i] \land \text{pair\_inf}[i] \land \neg\text{pair\_zero}[i] \land \neg\text{pair\_nan}[i]
\end{aligned}$$

- **`0 × Inf` 非法判定**：必须在同一槽位 `i` 内判定 `pair_inf[i] & pair_zero[i]`，绝不能先跨槽 OR 再相与，防止 `slot0 = Inf×1` 与 `slot1 = 0×2` 误报 `0 × Inf`；
- **`±Inf` 符号区分**：`pos_inf[i] = pair_infinity[i] & ~product_negative[i]`，`neg_inf[i] = pair_infinity[i] & product_negative[i]`；
- **`sNaN` 汇入非法标志**：`invalid_sources[i] = element_used[i] & (a_signaling[i] | b_signaling[i] | (pair_inf[i] & pair_zero[i]))`。

### 4.2 Lane 级汇总归约（打入 S1 寄存器）

$$\begin{aligned}
\text{special}[\text{NAN}]     &= \bigvee_i (\text{element\_used}[i] \land \text{pair\_nan}[i]) \\
\text{special}[\text{POS\_INF}] &= \bigvee_i \text{pos\_inf}[i] \\
\text{special}[\text{NEG\_INF}] &= \bigvee_i \text{neg\_inf}[i] \\
\text{special}[\text{INVALID}] &= \Big(\bigvee_i \text{invalid\_sources}[i]\Big) \lor \Big(\text{special}[\text{POS\_INF}] \land \text{special}[\text{NEG\_INF}]\Big) \\
\text{all\_negative}           &= \bigwedge_i (\neg\text{element\_used}[i] \lor \text{product\_negative}[i])
\end{aligned}$$

- **`+Inf + (-Inf) -> Invalid`**：当同一 Lane 内同时存在至少一个 `+Inf` 和一个 `-Inf` 乘积项时，立即置位 `INVALID`；跨 Lane、跨 Group 及与累加源 `C` 的 `+Inf + (-Inf)` 也在 Group S5 与 Top S6 按相同规则逐级检测。
- **`all_negative`（精确 `-0.0` 归约）**：仅当 Lane 内所有活跃乘积的符号均为负（且后续求和幅值为 `0`）时，向 Group 报告该 Lane 为负零候选。

---

## 5. 四类 Lane 的特殊值硬件裁剪对比

| Lane 类型 | S1 特殊值寄存器 | `product_active` | 门控与裁剪策略 |
|---|---|---|---|
| **Full (`dp_lane_unpack`, `QE_ONLY=0`)** | 4-bit `special` + 1-bit `all_neg` | 4-bit（T/H/Q 槽位） | `special` 仅在 `T/H/MXFP8` 时使能写时钟，MXFP6/E/INT8 读侧清 `0` |
| **QE (`dp_lane_unpack`, `QE_ONLY=1`)** | 4-bit `special` + 1-bit `all_neg` | 4-bit（Q 槽位） | 仅 `MXFP8` 使能 `special` 触发器；E 模式关闭 `product_active` 送入 `MAX` |
| **Q (`dp_lane_unpack_q`)** | 4-bit `special` + 1-bit `all_neg` | 4-bit（Q 槽位） | 纯 4 槽 Q 配对，无 T/H/E 路由 MUX |
| **E (`dp_lane_unpack_e`)** | **0 bit（无 `special` 寄存器）** | **0 bit（无 `MAX` 树）** | 仅保留 8-bit `product_negative`（S3 直接 `&product_negative` 生成 `all_negative`）；Scale NaN 在 Group S5 合成 |
