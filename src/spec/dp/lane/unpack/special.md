> 功能：定义 Lane 解包阶段三种解码原语的特殊值判定、指数/尾数安全钳位以及 A/B 逐元素配对与 2-bit 按位 OR 归约逻辑；范围：S0–S1 特殊值分析与全流水线 2-bit 闭环归约（Finite / +Inf / -Inf / NaN）；版本：v2.0；修改时间：2026-12-02 11:50:00 +08:00；对应代码：[dp_defs.vh](../../../verilog/parameter/dp_defs.vh)、[dp_decode_th_int.v](../../../verilog/unpack/dp_decode_th_int.v)、[dp_decode_q_byte.v](../../../verilog/unpack/dp_decode_q_byte.v)、[dp_decode_e_nibble.v](../../../verilog/unpack/dp_decode_e_nibble.v)、[dp_lane_unpack.v](../../../verilog/unpack/dp_lane_unpack.v)、[dp_lane_unpack_q.v](../../../verilog/unpack/dp_lane_unpack_q.v)、[dp_lane_unpack_e.v](../../../verilog/unpack/dp_lane_unpack_e.v)、[dp_c_unpack.v](../../../verilog/unpack/dp_c_unpack.v)。

# Lane 解包阶段特殊值分析与 2-bit 闭环归约（Special-Value Decode & Reduction）

本文档说明 S1 解包阶段如何对 11 种输入格式的特殊值（`NaN`、`±Inf`、`±0`、次正规数 Subnormal）进行分类与数值钳位，以及全流水线如何通过**2-bit 按位 OR 闭环编码**极简地完成乘法配对与多级加法特殊值归约。

---
加法：只要包含NAN｜ -Inf+Inf 输出就是nan； ±Inf加其他都是本身；
乘法`±0 × ±Inf` 或 `±Inf × ±0` 输出nan；±Infx±Inf 仍是±Inf 符号使用疑惑的符号类型
## 1. 特殊值编码体系（不区分 qNaN / sNaN，无独立 `invalid`）

所有常量定义见 [dp_defs.vh](../../../verilog/parameter/dp_defs.vh)。

### 1.1 元素级分类 `class`（2-bit，仅存在于 S0→S1 组合阶段）

| 编码 | 宏名 | 语义说明 |
|---|---|---|
| `2'd0` | `DP_CLASS_ZERO` | 精确零 `±0`（浮点 `exp=0, frac=0`；INT8 数值为 `0`） |
| `2'd1` | `DP_CLASS_FINITE` | 非零有限数（含正规数 Normal 与次正规数 Subnormal） |
| `2'd2` | `DP_CLASS_INF` | 无穷大 `±Inf`（仅 TF32 / FP16 / BF16 / MXFP8_E5M2） |
| `2'd3` | `DP_CLASS_NAN` | 非数 `NaN`（不区分 `qNaN` 与 `sNaN`，统一映射为规范 `qNaN`） |

### 1.2 全流水线 2-bit 闭环特殊值编码 `DP_SPECIAL_W = 2`

| 2-bit 编码 `sp[1:0]` | 宏名 | 含义 | S8 输出映射 |
|---|---|---|---|
| **`2'b00`** | `DP_SP_FINITE` | 有限数（含 `±0`） | 正常 FP32 舍入结果 |
| **`2'b01`** | `DP_SP_POS_INF` | `+Inf` | `32'h7F80_0000` |
| **`2'b10`** | `DP_SP_NEG_INF` | `-Inf` | `32'hFF80_0000` |
| **`2'b11`** | `DP_SP_NAN` | `NaN`（统一吸收 `qNaN / sNaN / 0×±Inf / (+Inf)+(-Inf)`） | `32'h7FC0_0000` |

> **核心优势（加法特殊值法则 = 按位 OR）**：
> `00 | xy = xy`、`01 | 01 = 01`、`10 | 10 = 10`、**`01 | 10 = 11`（`+Inf + (-Inf)` 自动变成 `NaN`）**、`11 | xy = 11`（`NaN` 自动吸收一切）。因此 Lane 内、Group 内与 Top 全局（含 `C`）的所有加法归约均退化为**单个 2-bit 按位 OR**，触发器减半且零额外交叉检测门。

---

## 2. 三种底层解码原语的特殊值逻辑与数值钳位

### 2.1 `dp_decode_th_int`（TF32 / FP16 / BF16 / INT8）

对应代码：[dp_decode_th_int.v](../../../verilog/unpack/dp_decode_th_int.v)（按 16-bit half-lane 解码，`ATOM_INDEX = 0/1`，TF32 仅使用 Atom 0）。

| 格式 | `NaN` 判定 | `Inf` 判定 | `Zero` 判定 | 指数钳位（`out_th_exponent`） | 尾数钳位（`out_th_mantissa`） |
|---|---|---|---|---|---|
| **TF32 / BF16** | `exp==8'hFF & frac!=0` | `exp==8'hFF & frac==0` | `exp==0 & frac==0` | `NaN / Inf / Subnormal / Zero` 全部钳位为 **`1`**（其余透传 `exp_raw`） | `NaN / Inf` 强制清 **`0`**；正常/次正规拼隐含位 `{exp_nz, frac}`（BF16 低对齐 8-bit） |
| **FP16** | `exp==5'h1F & frac!=0` | `exp==5'h1F & frac==0` | `exp==0 & frac==0` | 同上（5-bit 扩展至 8-bit） | `NaN / Inf` 强制清 **`0`**；其余 `{exp_nz, frac[9:0]}`（11-bit） |
| **INT8** | 无 | 无 | `raw_int == 8'h00` | 不使用指数路径 | 补码转 8-bit 无符号幅值（保留 `abs(-128) = 128`），`class` 仅区分 `ZERO / FINITE` |

### 2.2 `dp_decode_q_byte`（MXFP8 E4M3/E5M2、MXFP6 E3M2/E2M3）

对应代码：[dp_decode_q_byte.v](../../../verilog/unpack/dp_decode_q_byte.v)（单字节纯组合解码，统一重偏置至 `DP_Q_BIAS = 15` 的 5-bit 指数与 `U4 (I1F3)` 幅值）。

| 格式 | `NaN` 判定 | `Inf` 判定 | `Zero` 判定 | 指数钳位（`out_exponent`） | 幅值钳位（`out_magnitude`） |
|---|---|---|---|---|---|
| **MXFP8 E5M2** | `exp==5'h1F & frac!=0` | `exp==5'h1F & frac==0` | `exp==0 & frac==0` | `NaN / Inf` 钳位为 **`1`**；`Subnormal/Zero` 取 `1 + 0`；正规取 `exp_raw` | `NaN / Inf` 强制清 **`0`**；其余 `{exp_nz, frac[1:0], 1'b0}` |
| **MXFP8 E4M3** | `exp==4'hF & frac==3'h7`（`0x7F / 0xFF`） | **无 Inf**（恒 `0`） | `exp==0 & frac==0` | `NaN` 钳位为 **`1`**；`Subnormal/Zero` 取 `1 + 8`；正规取 `exp_raw + 8` | `NaN` 强制清 **`0`**；其余 `{exp_nz, frac[2:0]}` |
| **MXFP6 E3M2 / E2M3** | **无 NaN**（恒 `0`） | **无 Inf**（恒 `0`） | `exp==0 & frac==0` | `Subnormal/Zero` 取 `1 + offset(12/14)`；正规取 `exp_raw + offset` | 全部 `{exp_nz, frac_aligned}` |

### 2.3 `dp_decode_e_nibble`（MXFP4 / NVFP4 / HiF4）

对应代码：[dp_decode_e_nibble.v](../../../verilog/unpack/dp_decode_e_nibble.v)（单 4-bit Nibble 纯组合解码）。

- **无 `Inf`、无 `NaN`**：三种 FP4 元素格式本身不存在无穷大与非数编码（仅在 Group 层由 Block Scale `0xFF / 0x7F` 引入 Scale NaN）。
- **仅存在 `±0` 判定**：低 3-bit `payload == 3'd0` 时幅值为 `0`、保留符号位用于精确 `-0.0` 归约。

### 2.4 指数与尾数安全钳位的设计目的

1. **`NaN / Inf` 尾数强行清 `0`**：隔离乘法器无效翻转功耗，并防止有限路径产生垃圾值；
2. **`Subnormal` 指数钳位为 `1`（隐含位 `exp_nz = 0`）**：将次正规数统一纳入与正规数完全一致的指数加减公式；
3. **`Zero / NaN / Inf` 指数钳位为 `1`**：配合 `product_active` 掩码彻底屏蔽其参与 S2 `MAX` 树竞争。

---

## 3. 2-Atom 组合容器对齐（高位补 0 机制）

在全精度/QE 共用的 [dp_lane_unpack.v](../../../verilog/unpack/dp_lane_unpack.v) 中，每个 32-bit Lane 划分为 2 个 16-bit Atom，组合槽位按最大并行度 E（每 Atom 4 元素）定宽：`DP_UNPACK_ATOM_CLASS_W = 8`、`DP_UNPACK_ATOM_SIGN_W = 4`。

- **T/H**（1 元素/Atom）：有效 `class` 占 `[1:0]`，高 6-bit 补 `0`；
- **Q / INT8**（2 元素/Atom）：有效 `class` 占 `[3:0]`，高 4-bit 补 `0`；
- **E**（4 元素/Atom）：占满 `[7:0]`。

> **零面积开销**：上述补零仅存在于 S0→S1 组合路由，不打入触发器，在 Pre-S1 归约后由综合常量传播完全消除。

---

## 4. 全流水线特殊值计算与归约逻辑

### 4.1 乘法配对（仅在 Lane S0→S1 内部产生 `0 × ±Inf -> NaN`）

对每个活跃槽位 `i`（`element_used[i] == 1`）：

$$\begin{aligned}
\text{product\_negative}[i] &= \text{element\_used}[i] \land (a\_\text{sign}[i] \oplus b\_\text{sign}[i]) \\
\text{product\_active}[i]   &= \text{element\_used}[i] \land (a\_\text{class}[i] == \text{FINITE}) \land (b\_\text{class}[i] == \text{FINITE}) \\
\text{pair\_nan\_eff}[i]    &= \text{pair\_nan}[i] \lor (\text{pair\_inf}[i] \land \text{pair\_zero}[i]) \\
\text{pos\_inf\_src}[i]     &= \text{element\_used}[i] \land \big(\text{pair\_nan\_eff}[i] \lor (\text{pair\_inf}[i] \land \neg\text{product\_negative}[i])\big) \\
\text{neg\_inf\_src}[i]     &= \text{element\_used}[i] \land \big(\text{pair\_nan\_eff}[i] \lor (\text{pair\_inf}[i] \land \text{product\_negative}[i])\big)
\end{aligned}$$

- **`NaN × x` 与 `0 × ±Inf`**：同时置位 `pos_inf_src[i]` 与 `neg_inf_src[i]` → 该槽贡献 `2'b11 (DP_SP_NAN)`；
- **跨槽位独立配对**：先在单槽 `i` 内判定 `pair_inf & pair_zero`，确保 `slot0 = Inf×1` 与 `slot1 = 0×2` 不会误报 `0 × Inf`。

### 4.2 三级加法归约（Lane → Group → Top + C，全程 2-bit 按位 OR）

1. **Lane S1 出口**：`lane_sp = {|neg_inf_src, |pos_inf_src}`（同 Lane 内 `+Inf + (-Inf)` 自动 OR 为 `2'b11`）；
2. **Group S5 出口**：`group_sp = lane0_sp | lane1_sp | {2{r4_scale_nan}}`（两 Lane 相加与 Scale NaN 合并为单行按位 OR）；
3. **Top S6 全局对齐（含 `C`）**：
   - `dp_c_unpack` 直接输出 2-bit `c_sp`（NaN→`2'b11`，±Inf→`{c_sign, ~c_sign}`，其余→`2'b00`）；
   - `dp_global_align` 先按 `in_source_active[k]` 屏蔽非参与扩展组，再对全部 `N = TOTAL_GROUPS + 1` 个源执行一次 2-bit 按位 OR：`global_sp = |_{k=0}^{N-1} eff_sp[k]`；
4. **Top S8 输出**：`2'b11 -> qNaN`、`2'b01 -> +Inf`、`2'b10 -> -Inf`、`2'b00 -> 有限数`。

---

## 5. 四类 Lane 的特殊值硬件裁剪对比

| Lane 类型 | S1 特殊值寄存器 | `product_active` | 门控与裁剪策略 |
|---|---|---|---|
| **Full (`dp_lane_unpack`, `QE_ONLY=0`)** | **2-bit** `special` + 1-bit `all_neg` | 4-bit（T/H/Q 槽位） | `special` 仅在 `T/H/MXFP8` 时使能写时钟，MXFP6/E/INT8 读侧清 `0` |
| **QE (`dp_lane_unpack`, `QE_ONLY=1`)** | **2-bit** `special` + 1-bit `all_neg` | 4-bit（Q 槽位） | 仅 `MXFP8` 使能 `special` 触发器；E 模式关闭 `product_active` 送入 `MAX` |
| **Q (`dp_lane_unpack_q`)** | **2-bit** `special` + 1-bit `all_neg` | 4-bit（Q 槽位） | 纯 4 槽 Q 配对，无 T/H/E 路由 MUX |
| **E (`dp_lane_unpack_e`)** | **0 bit（无 `special` 寄存器）** | **0 bit（无 `MAX` 树）** | 仅保留 8-bit `product_negative`；Group S5 直接输出 `{2{r5_scale_nan}}` |
