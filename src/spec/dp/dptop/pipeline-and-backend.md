> 功能：定义 DP-Top 后端（S5 C 解包、S6 全局对齐、S7 可扩展 CSA/CPA、S8 FP32 规格化与舍入）的微架构设计；范围：S5–S8 共享后端数据通路；版本：v2.0.1；修改时间：2026-12-02 22:41:56 +08:00；对应代码：[dp_top.v](../../../verilog/top/dp_top.v)、[dp_c_unpack.v](../../../verilog/unpack/dp_c_unpack.v)、[dp_global_align.v](../../../verilog/top/common/dp_global_align.v)、[dp_bidir_shift.v](../../../verilog/arithmetic/dp_bidir_shift.v)、[dp_rtz_shift.v](../../../verilog/arithmetic/dp_rtz_shift.v)、[dp_final_csa_sum.v](../../../verilog/arithmetic/dp_final_csa_sum.v)、[dp_fp32_round.v](../../../verilog/arithmetic/dp_fp32_round.v)。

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
2. **全局 `E_max` 选择**：S5 已寄存 Base Group 和 C 的有限非零标志。S6 结合参与掩码排除特殊值、零和整数。源数不超过五时，由 [dp_max_select.v](../../../verilog/arithmetic/dp_max_select.v) 并行比较所有 `in_compare_exp` 并单热选择公共指数。较大配比继续使用分层 MAX 树。
3. **Group 双向移位与 C 单向移位**：小配比为每个候选指数并行预计算移位方向和距离。在 MAX 选定后用同一个单热信号选择位移控制。较大配比从公共指数和各源容器指数计算差值。C 的 24 位尾数已左对齐，有限非零 C 始终只需右移。
4. **反码及延迟加一**：参与的负数叶子以反码寄存，延迟 `+1` 通过 `out_cin_sum` 进入 S7 的 CSA 树。S7 从已寄存的反码叶子全 1 检出负零，非参与源在此归约中视为真。

### 2.2 S6 叶子寄存器按源时钟门控

在 [dp_top.v](../../../verilog/top/dp_top.v) 中，每个源的 37-bit S6 叶子寄存器独立受 `rst_n & r5_valid & s5_source_active[i]` 使能控制，并在 S7 读侧用 `s6_source_active[i]` 掩码清零，确保异构非参与扩展组在 S6–S7 零翻转、零数值泄漏。

---

## 3. S7 可扩展 CSA 规约与唯一 CPA（`dp_final_csa_sum`）

实现位于 [dp_final_csa_sum.v](../../../verilog/arithmetic/dp_final_csa_sum.v)，参数化支持 `N = 2..17` 个 37-bit 叶子外加 1 项零扩展的 `in_cin_sum`，总操作数 **`OPERANDS = N + 1 ∈ [3, 18]`**，输出位宽 `SUM_W = GLOBAL_W + clog2(N)`（40~42 bit）：

| `TOTAL_GROUPS` | 物理源 `N` | 总操作数 `M = N+1` | `SUM_W` | CSA 压缩树拓扑（末尾接唯一 `SUM_W`-bit CPA） |
|---:|---:|---:|---:|---|
| 4（如 `T8H16Q32E64 / E64 / Q32E64`） | 5 | **6** | 40 | `4:2 + 3:2` → 唯一 CPA |
| 6（如 `T8H16Q32E96`） | 7 | **8** | 40 | `2×4:2 → 4:2` → 唯一 CPA |
| 8（如 `Q64 / Q64E64 / Q64E128`） | 9 | **10** | 41 | `2×4:2 → 4:2 + 3:2` → 唯一 CPA |
| 12（如 `E192 / Q96E192`） | 13 | **14** | 41 | `3×4:2 → 2×4:2 → 4:2` → 唯一 CPA |
| 16（如 `E256 / Q128E256`） | 17 | **18** | 42 | **对称 10-XOR 深度**：`6×3:2 → 3×4:2 → 2×3:2 → 4:2` → 唯一 CPA |

- **最终 CPA**：[dp_fast_add.v](../../../verilog/arithmetic/dp_fast_add.v) 用分组超前进位对两条压缩行求和。
- **INT32 复用**：整数模式下 `in_c_int` 经对齐后通过同一套 CSA+CPA 与 Group 整数和相加，S7 输出截断低位 `[INT_GLOBAL_F +: 32]` 寄存为 `r7_int_result`，S8 直接 mux 输出，无需额外 32-bit 整数加法器。

---

## 4. S8 FP32 规格化、Subnormal 右移与 RNE 舍入（`dp_fp32_round`）

实现位于 [dp_fp32_round.v](../../../verilog/arithmetic/dp_fp32_round.v)，将 S7 的 40~42 bit 有符号和转换为 IEEE-754 FP32：

1. 用低位并行归约生成二补码绝对值的各位翻转条件。正规数路径用 LZD 选择左移量，同时计算带偏指数 `anchor + SUM_W - GLOBAL_MAG_W + 127 - leading`。
2. 次正规路径用原始幅值和 `-126 - (anchor + SUM_W - GLOBAL_MAG_W)` 直接计算对齐位置。次正规移位、粘滞位累积与正规数的 LZD 并行。
3. 选择 26 位 `{sig24, guard, sticky}` 窗口，用 `guard & (sticky | LSB)` 决定 RNE 增量。各尾数位通过低位归约生成进位，指数增量与尾数舍入并行准备。保留次正规升格、溢出、正负零和特殊值打包语义。S8 输出级按请求类型选择 FP32 或 INT32。
