> 功能：定义 DP-Top 后端（S5 C 解包、S6 全局对齐、S7 可扩展 CSA/CPA、S8 FP32 规格化与舍入）的微架构设计；范围：S5–S8 共享后端数据通路；版本：v2.0.1；修改时间：2026-12-04 13:42:00 +08:00；对应代码：[dp_top.v](../../../verilog/top/dp_top.v)、[dp_c_unpack.v](../../../verilog/unpack/dp_c_unpack.v)、[dp_global_align.v](../../../verilog/top/common/dp_global_align.v)、[dp_bidir_shift.v](../../../verilog/arithmetic/dp_bidir_shift.v)、[dp_rtz_shift.v](../../../verilog/arithmetic/dp_rtz_shift.v)、[dp_final_csa_sum.v](../../../verilog/arithmetic/dp_final_csa_sum.v)、[dp_fp32_round.v](../../../verilog/arithmetic/dp_fp32_round.v)。

# S5–S8 共享后端微架构（Shared Backend Pipeline）

后端负责将 `TOTAL_GROUPS` 个 Group 的 S5 令牌与累加操作数 `C` 合并为最终 32-bit `FP32` 或 `INT32` 输出。全部逻辑完全参数化，不依赖前端 Group 的具体混合配比。

---

## 1. S1–S5 累加源 `C` 延迟与 S5 解包（`dp_c_unpack`）

- **原始 32-bit 延迟链（S1–S4）**：`in_c` 在 S1–S4 仅以紧凑 32-bit 寄存器链逐拍前推（不提前展开为宽定点，节省 4 级宽 FF）。
- **S5 解包（[dp_c_unpack.v](../../../verilog/unpack/dp_c_unpack.v)）**：
  - **FP32 路径**：解析符号 `r5_c_negative`、规范化 24-bit 尾数 `r5_c_mag24`（次正规数在 S5 经 `dp_lzd` + 左移直接归一至 MSB，确保 `z_C == 0`）、10-bit 无偏指数 `r5_c_anchor` 与 2-bit 特殊值编码；
  - **INT32 路径（仅 `ALLOW_INT8 == 1`）**：移除历史 `-in_data` 冗余取反逻辑，32-bit 补码 `r5_c_int` 直接旁路进入 S6/S7。

---

## 2. S6 全局对齐（`dp_global_align`）

实现位于 [dp_global_align.v](../../../verilog/top/common/dp_global_align.v)，处理 `N = TOTAL_GROUPS + 1` 个源（`0 .. TOTAL_GROUPS-1` 为 Group，`N-1` 为 `C`）。v2.0 已彻底清除历史 `in_z` 端口、`PRECOMPUTED_EXPONENT=0` 与 `DELAYED_NEGATE=0` 遗留分支。

### 2.1 四步核心电路

1. **参与屏蔽 2-bit 特殊值按位 OR 归约**：所有源的 2-bit `in_special` 先与 `in_source_active[i]` 相与后再按位 OR 归约（`01 | 10 = 11` 自动将 `+Inf + (-Inf)` 归约为 `NaN`）。
2. **参与屏蔽全局 `E_max` 选择**：仅当 `in_enable & in_source_active[i] & ~in_integer & (magnitude != 0) & (special == 0)` 时该源参与 [dp_max_tree.v](../../../verilog/arithmetic/dp_max_tree.v)，直接比较 S5 预计算好的 `in_compare_exp`，输出全局最大指数 `out_anchor`（即 $E_{\max}$）。
3. **非对称对齐移位器（Group 双向 + C 单向）**：
   - **Group 源（`0 .. N-2`）**：计算 11-bit 有符号净移位量 `net_shift = raw_anchor - out_anchor`，驱动 [dp_bidir_shift.v](../../../verilog/arithmetic/dp_bidir_shift.v)（`W = GLOBAL_MAG_W = 36`）一次完成消前导零左移或对齐右移；
   - **C 源（`N-1`）**：因 S5 已将 `sig24` 左对齐至 MSB，恒有 `out_anchor >= raw_anchor`，仅实例化轻量单向 **24-bit 输入右移器** [dp_rtz_shift.v](../../../verilog/arithmetic/dp_rtz_shift.v)（`IN_W = 24, W = 36`），消除双向移位开销。
4. **反码延迟加一（Delayed Ones'-Complement）与负零归约**：
   - 非参与源强制 `result_magnitude = 0`、`eff_negative = 0`；
   - 有效负源仅经过 **1 级 XOR 取反**生成 37-bit `signed_leaf`，彻底把 37-bit 补码进位链移出 S6 关键路径；
   - 所有有效负源的延迟 `+1`（INT8 下 `C` 不产生 `+1`）经轻量 popcount 累加为 `out_cin_sum[CIN_W-1:0]` 送入 S7 CSA；
   - 负零归约：`negative_zero[i] = ~in_source_active[i] | (in_negative[i] & (result_magnitude == 0))`，全源相与得 `out_negative_zero`。

### 2.2 S6 叶子寄存器按源时钟门控

在 [dp_top.v](../../../verilog/top/dp_top.v) 中，每个源的 37-bit S6 叶子寄存器独立受 `rst_n & r5_valid & s5_source_active[i]` 使能控制，并在 S7 读侧用 `s6_source_active[i]` 掩码清零，确保异构非参与扩展组在 S6–S7 零翻转、零数值泄漏。

---

## 3. S7 可扩展 CSA 规约与唯一 CPA（`dp_final_csa_sum`）

实现位于 [dp_final_csa_sum.v](../../../verilog/arithmetic/dp_final_csa_sum.v)，参数化支持 `N = 2..17` 个 37-bit 叶子外加 1 项零扩展的 `in_cin_sum`，总操作数 **`OPERANDS = N + 1 ∈ [3, 18]`**，输出位宽 `SUM_W = GLOBAL_W + clog2(N)`（40~42 bit）：

| `TOTAL_GROUPS` | 物理源 `N` | 总操作数 `M = N+1` | `SUM_W` | CSA 压缩树拓扑（末尾接唯一 `SUM_W`-bit CPA） |
|---:|---:|---:|---:|---|
| 4（如 `T8H16Q32E64 / E64 / Q32E64 / Q32`） | 5 | **6** | 40 | `4:2 + 3:2` → 唯一 CPA |
| 6（如 `T8H16Q32E96`） | 7 | **8** | 40 | `2×4:2 → 4:2` → 唯一 CPA |
| 8（如 `Q64E64 / Q64E128`） | 9 | **10** | 41 | `2×4:2 → 4:2 + 3:2` → 唯一 CPA |
| 12（如 `E192 / Q96E192`） | 13 | **14** | 41 | `3×4:2 → 2×4:2 → 4:2` → 唯一 CPA |
| 16（如 `E256 / Q128E256`） | 17 | **18** | 42 | **对称 10-XOR 深度**：`6×3:2 → 3×4:2 → 2×3:2 → 4:2` → 唯一 CPA |

- **INT32 复用**：整数模式下 `in_c_int` 经对齐后通过同一套 CSA+CPA 与 Group 整数和相加，S7 输出截断低位 `[INT_GLOBAL_F +: 32]` 寄存为 `r7_int_result`，S8 直接 mux 输出，无需额外 32-bit 整数加法器。

---

## 4. S8 FP32 规格化、Subnormal 右移与 RNE 舍入（`dp_fp32_round`）

实现位于 [dp_fp32_round.v](../../../verilog/arithmetic/dp_fp32_round.v)，将 S7 的 40~42 bit 有符号和转换为 IEEE-754 FP32：

1. **原码提取与单向左移规格化**：提取符号（含 `in_sum == 0 & in_negative_zero` 处理）与无符号幅值，经 [dp_lzd.v](../../../verilog/arithmetic/dp_lzd.v) 检出前导零 `leading`，**单向 `SUM_W`-bit 左移器**将最高有效 1 对齐至 MSB，同时并行计算 11-bit 有符号无偏指数 `exponent_value = in_anchor + (SUM_W - GLOBAL_MAG_W) - leading`。
2. **零比较器 26-bit 窗口提取**：
   - 正规数路径直接切片 `{sig24, Guard, Sticky}`（26-bit），无任何比较器；
   - 次正规数路径（`exponent_value < -126`）通过 **5 级（移位 1/2/4/8/16）26-bit 粘滞位保持右移器（Sticky-Preserving Right Barrel Shifter）** 将有效位右移至次正规对齐位置，下溢超 25 位直接归零但保留粘滞位。
3. **统一 25-bit RNE 进位器与特殊值打包**：
   - 根据 `{LSB, Guard, Sticky}` 计算 `round_up = G & (S | LSB)`，用单个 25-bit 加法器统一处理尾数进位、次正规数进位升格为最小正规数（`exp = 1`）、以及指数 `>= 128` 溢出至 `±Inf`；
   - 顶层 S8 组合直接按 2-bit `r7_special`（`11=qNaN / 01=+Inf / 10=-Inf / 00=Finite`）与 `r7_is_int8` 打包最终 `out_d[31:0]` 并经输出寄存器锁存，精确满足固定 `L = 8`。
