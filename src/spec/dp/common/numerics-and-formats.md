> 功能：定义 11 种支持格式的位编码、Block Scale 语义、舍入与特殊值传播规则；范围：DP 全流水线数值语义；版本：v2.0；修改时间：2026-12-02 10:05:00 +08:00；对应代码：[dp_defs.vh](../../../verilog/parameter/dp_defs.vh)、[dp_decode_th_int.v](../../../verilog/unpack/dp_decode_th_int.v)、[dp_decode_q_byte.v](../../../verilog/unpack/dp_decode_q_byte.v)、[dp_decode_e_nibble.v](../../../verilog/unpack/dp_decode_e_nibble.v)、[dp_scale_unpack.v](../../../verilog/unpack/dp_scale_unpack.v)。

# 数值格式、Scale 语义与特殊值合同（Numerics & Special Values）

## 1. 支持的 11 种输入数据类型

编码定义见 [dp_defs.vh](../../../verilog/parameter/dp_defs.vh)。

| 类别 | `datatype` 编码 | 格式名 | 位结构 `(S/E/F)` | Bias | 每 Group 元素数 | Scale 格式与共享粒度 | 特殊值能力 |
|---|---|---|---|---:|---:|---|---|
| **T** | `0` (`DP_DT_TF32`) | TF32 | `1 / 8 / 10`（低 13b 补零） | 127 | 2 | `NONE (0)` | `±0, ±Inf, NaN` |
| **H** | `1` (`DP_DT_FP16`) | FP16 | `1 / 5 / 10` | 15 | 4 | `NONE (0)` | `±0, ±Inf, NaN, Subnormal` |
| **H** | `2` (`DP_DT_BF16`) | BF16 | `1 / 8 / 7` | 127 | 4 | `NONE (0)` | `±0, ±Inf, NaN, Subnormal` |
| **Q** | `3` (`DP_DT_MX8_E4M3`) | MXFP8 E4M3 | `1 / 4 / 3` | 7 | 8 | `E8M0 (1)` / 32 elem（4 Group） | `±0, NaN(0x7F/0xFF), Subnormal`（无 Inf） |
| **Q** | `4` (`DP_DT_MX8_E5M2`) | MXFP8 E5M2 | `1 / 5 / 2` | 15 | 8 | `E8M0 (1)` / 32 elem（4 Group） | `±0, ±Inf, NaN, Subnormal` |
| **Q** | `5` (`DP_DT_MX6_E3M2`) | MXFP6 E3M2 | `1 / 3 / 2`（高 6b 对齐） | 3 | 8 | `E8M0 (1)` / 32 elem（4 Group） | `±0, Subnormal`（无 Inf/NaN） |
| **Q** | `6` (`DP_DT_MX6_E2M3`) | MXFP6 E2M3 | `1 / 2 / 3`（高 6b 对齐） | 1 | 8 | `E8M0 (1)` / 32 elem（4 Group） | `±0, Subnormal`（无 Inf/NaN） |
| **E** | `7` (`DP_DT_MXFP4`) | MXFP4 E2M1 | `1 / 2 / 1` | 1 | 16 | `E8M0 (1)` / 32 elem（2 Group） | `±0, Subnormal`（无 Inf/NaN） |
| **E** | `8` (`DP_DT_NVFP4`) | NVFP4 E2M1 | `1 / 2 / 1` | 1 | 16 | `E4M3 (2)` / 16 elem（1 Group） | `±0, Subnormal`（无 Inf/NaN） |
| **E** | `9` (`DP_DT_HIF4`) | HiF4 S1P2 | `S(1) + Mag(3)`（`mag × 2^-2`） | — | 16 | `E6M2 (3)` / 64 elem（4 Group）+ `e1/e2` | `±0`（无 Inf/NaN/Subnormal） |
| **I** | `10` (`DP_DT_INT8`) | INT8 | 8-bit 补码 `[-128, 127]` | — | 8 | `NONE (0)` | 精确整数环绕（Wrap-around），无特殊值 |

> **HiF4 层级缩放说明**：每个 4-bit 元素幅值为 `mag × 2^-2`（`mag ∈ 0..7`）；每 4 元素共享 1-bit `e1`（`× 2^{e1}`），每 8 元素共享 1-bit `e2`（`× 2^{e2}`），每 64 元素（或 96 元素尾块 32 元素）共享 8-bit 无符号 `E6M2` 组级 Scale。

## 2. Block Scale 编码规范

解码逻辑位于 [dp_scale_unpack.v](../../../verilog/unpack/dp_scale_unpack.v)，采用**无偏指数（Unbiased Exponent）+ 无符号定点数尾数**统一表示：

| `scale_datatype` | 格式 | 位结构 | Bias | 数学值 | NaN 编码 | 特殊说明 |
|---|---|---|---|---|---|---|
| `0` (`DP_SC_NONE`) | 无 Scale | — | — | `1.0` | 无 | 用于 TF32 / FP16 / BF16 / INT8 |
| `1` (`DP_SC_E8M0`) | UE8M0 | `E8` | 127 | `2^{e - 127}` | `0xFF` | 纯 2 的幂，无需尾数乘法 |
| `2` (`DP_SC_E4M3`) | Unsigned E4M3 | `[7]`忽略、`E4/F3` | 7 | 正规 `(1+f/8)·2^{e-7}`；次正规 `(f/8)·2^{-6}` | `0x7F / 0xFF` | `0x00 / 0x80` 为精确零；4-bit 尾数送入 Group 14×8 乘法器 |
| `3` (`DP_SC_E6M2`) | Unsigned E6M2 | `E6/F2` | 48 | `(1+f/4)·2^{e-48}` | `0xFF` | 无次正规数与零编码；3-bit 尾数左对齐为 4-bit 复用 14×8 乘法器 |

## 3. 累加与输出类型（C / D）

- **浮点模式（`datatype ∈ 0..9`）**：`in_c_datatype = 0 (FP32)`，`out_d_datatype = 0 (FP32)`，采用 **IEEE-754 最近偶数舍入（RNE, Round-to-Nearest-Even）**。
- **整数模式（`datatype = 10, INT8`）**：`in_c_datatype = 1 (INT32)`，`out_d_datatype = 1 (INT32)`，精确计算 $\sum A_i B_i + C \pmod{2^{32}}$。

## 4. 特殊值与负零传播规则（Special-Value & Signed-Zero Contract）

流水线内部以 **2-bit 闭环编码 `DP_SPECIAL_W = 2`**（`2'b00 = Finite`、`2'b01 = +Inf`、`2'b10 = -Inf`、`2'b11 = NaN`，不区分 `qNaN/sNaN` 且无独立 `invalid` 标志）逐级按位 OR 向上归约（Lane → Group → Global Align），详见 [special.md](../lane/special.md)：

1. **S8 输出映射**：`2'b11` → 规范安静 NaN `0x7FC0_0000`；`2'b01` → `+Inf (0x7F80_0000)`；`2'b10` → `-Inf (0xFF80_0000)`；`2'b00` → 有限数。
2. **`NaN` 产生条件（统一置 `2'b11`）**：
   - 任意参与计算的输入元素、累加源 `C` 或 Block Scale 为 `NaN`（含 `0xFF` UE8M0 / E6M2、`0x7F` E4M3）；
   - Lane 内同槽位乘法出现 `0 × ±Inf`；
   - 任意加法归约（Lane 内 / Group 内 / Top 多组与 `C`）同时出现 `+Inf (2'b01)` 与 `-Inf (2'b10)`（按位 OR 自动得 `2'b11`）。
3. **精确负零（`-0.0`）归约**：当所有**参与运算（active）**的乘积项与累加源 `C` 均为 `-0.0` 且最终和为 `0` 时，输出 `-0.0 (0x8000_0000)`；只要存在任一 `+0.0` 或有限非零抵消至 `0`，按 IEEE-754 RNE 规则输出 `+0.0 (0x0000_0000)`。
4. **异构非参与组屏蔽**：对于未参与当前请求的扩展 Group（`in_source_active[g] == 0`），其 `special` 被强行清零为 `2'b00`，负零归约贡献中性单位元 `1'b1`，严禁污染当前有效结果。
