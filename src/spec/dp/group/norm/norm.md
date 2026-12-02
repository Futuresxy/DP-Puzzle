> 功能：详述 S8 级有限和到 IEEE-754 FP32 规格化、次正规保 Sticky 右移、统一 25-bit RNE 舍入以及特殊值/INT32 出口选择的设计思路与硬件实现；范围：S7→S8 顶层最终规格化与舍入（`dp_fp32_round` + `dp_top` S8 出口）；版本：v2.0；修改时间：2026-12-02 19:38:00 +08:00；对应代码：[dp_fp32_round.v](../../../../verilog/arithmetic/dp_fp32_round.v)、[dp_lzd.v](../../../../verilog/arithmetic/dp_lzd.v)、[dp_top.v](../../../../verilog/top/dp_top.v)。

# S8 浮点规格化与 IEEE-754 RNE 舍入架构（Normalization & FP32 Rounding）

S8 是整个 DP 流水线的最后一级，负责将 S7 输出的 `SUM_W`-bit 精确补码总和 `r7_sum`（默认 4-Group 为 `40b`，16-Group 为 `42b`）与全局基准指数 `r7_common`（`E_max`）收敛为严格符合 **IEEE-754 Round-to-Nearest-Even (RNE)** 的 32-bit FP32 结果（或直接输出 INT32 / 2-bit 特殊值编码结果）。

---

## 1. 输入坐标与 S8 数据流总览

S7 寄存输出 `r7_sum[SUM_W-1:0]` 的定点格式为 **`S1 I(SUM_W - GLOBAL_MAG_W) F(GLOBAL_MAG_W - 1)`**（默认 `GLOBAL_MAG_W = 36`，故小数位固定为 `F35`，其中 bit `35` 的真实权重即 `2^(r7_common)`）：

```text
S7 寄存输出: r7_sum[SUM_W-1:0], r7_common (E_max), r7_negative_zero, r7_special[1:0], r7_is_int8
   │
   ├── 1) 符号-幅值提取 + 无加法器宽 LZD (dp_lzd, W=SUM_W)
   │      sign_value = in_sum[SUM_W-1] | ((in_sum == 0) & in_negative_zero)
   │      magnitude  = in_sum[SUM_W-1] ? -in_sum : in_sum
   │      └─▶ leading (前导零数), active (非零标志)
   │
   ├── 2) 单向左移规格化 (与指数重算并行)
   │      ├── norm_magnitude = magnitude << leading              // 一步将最高有效 1 顶到 SUM_W-1
   │      └── exponent_value = in_anchor + (SUM_W - 36) - leading
   │          └─▶ is_normal = (exponent_value >= -126)
   │
   ├── 3) 26-bit 紧凑舍入窗口 {sig24[23:0], G, S}
   │      ├── 正规路径  : 直接切片 {norm[MSB-:24], norm[MSB-24], |norm[MSB-25:0]}
   │      └── 次正规路径: 仅对 26-bit 窗口做 5 级 (1/2/4/8/16) 保 Sticky 桶形右移
   │                      (sub_shift = -126 - exponent_value; >=25 时直接下溢保留全局 Sticky)
   │
   ├── 4) 统一 25-bit RNE 舍入加法器 + 溢出/零打包
   │      round_inc   = G & (S | sig24[0])
   │      sig_rounded = {1'b0, sig24} + round_inc
   │      ├── 正规进位 (bit 24=1): exp+1, frac=0; 若 exp>127 饱和为 ±Inf
   │      └── 次正规进位 (bit 23=1): 自然落入 FP32 exp=1, frac=0 (自动升格为最小正规数!)
   │
   ▼  【dp_top S8 最终合流与寄存】
   ├── 特殊值覆盖: r7_special == 11 -> qNaN (0x7FC0_0000), 01 -> +Inf, 10 -> -Inf
   └── INT8 旁路 : r7_is_int8 ? r7_sum[INT_GLOBAL_F +: 32] : fp32_result  ──▶ out_d[31:0]
```

---

## 2. 核心设计思路与硬件亮点

### 2.1 指数重算公式的物理意义

在 S6 对齐完成后，每个 Group 的 `1.xxx` 顶点（整数 bit 0）位于 `GLOBAL_MAG_W - 1 = 35`，其真实指数为 `in_anchor = E_max`。S7 将 `N` 项累加后位宽扩至 `SUM_W`：
- 容器最高位 `magnitude[SUM_W - 1]` 比 bit `35` 高出 `MSB_OFFSET = SUM_W - GLOBAL_MAG_W` 位（4-Group 时 `+4`，16-Group 时 `+6`）；
- 左移 `leading` 位把首个有效 `1` 顶到 `SUM_W - 1` 后，该有效 `1` 的真实无偏指数即为：
  $$\text{exponent\_value} = \text{in\_anchor} + (\text{SUM\_W} - \text{GLOBAL\_MAG\_W}) - \text{leading}$$
- 整个计算与 `magnitude << leading` **完全并行**，不增加额外串行级数。

### 2.2 为什么次正规右移只做 26-bit，而不是 `SUM_W`-bit？

- **关键观察**：无论输入 `SUM_W` 是 40-bit 还是 42-bit，只要先完成 `magnitude << leading` 并提取出 **26-bit 窗口 `{sig24, G, S}`**，低位所有超过 25 位的信息都已经**无损压缩进最低位 `S`（Sticky）**中；
- 当 `exponent_value < -126` 进入次正规路径时，只需要对这 **26-bit** 做 5 级（右移 `1 / 2 / 4 / 8 / 16`）保 Sticky 右移（每一级把被移出的位实时 OR 进 `window[0]`），移位量 `≥ 25` 时直接下溢为 `{25'd0, |norm_window}`；
- 相比直接对 42-bit 做次正规右移，**右移桶形移位器面积缩小近 40%**，且保留严格 bit-exact 的 IEEE-754 次正规 RNE 舍入语义。

### 2.3 一条 25-bit 加法器统一处理 RNE、次正规升格与溢出

- IEEE-754 最近偶数舍入条件：`round_inc = G & (S | LSB)`，加到 `24-bit` 尾数得到 `25-bit` `sig_rounded = {1'b0, sig24} + round_inc`：
  - **正规数**：若 `sig_rounded[24] == 1`（例如 `1.111...1 + 1 = 10.000...0`），则 `normal_carry = 1`，指数 `+1` 且 23-bit 尾数直接清零；若加一后 `exponent_after_carry > 127`（即超过 FP32 最大正规指数），直接钳位为 `±Inf`；
  - **次正规数**：次正规输出直接打包 `{8'd0, sig_rounded[23:0]}`（其中 `sig_rounded[23]` 正好落在 FP32 指数域最低位 bit 23！）。当最大次正规数 `0.111...1` 发生舍入进位时，`sig_rounded[23]` 自然变为 `1`、`sig_rounded[22:0]` 自然变为 `0`——**无需任何特殊比较器，自动平滑升格为最小正规数 `exp = 1, frac = 0`**！
- **全零与负零处理**：当 `active == 0`（`in_sum == 0`）时，`finite_bits` 屏蔽为 `0`，仅保留 `sign_value`（当所有参与源均为负零时 `sign_value = 1`，严格输出 IEEE-754 `-0.0`）。

### 2.4 INT8 与特殊值的零冲突合流（[dp_top.v](../../../../verilog/top/dp_top.v#L630-L651)）

- **INT8 功耗隔离**：当 `r7_is_int8 == 1` 时，`dp_fp32_round` 的全部输入强制钳位为 `0`，整块规格化/LZD/舍入电路零动态翻转；出口直接切片 `r7_sum[INT_GLOBAL_F +: 32]`（默认 `r7_sum[4 +: 32]`）输出 32-bit INT32 结果。
- **2-bit 特殊值内聚打包与功耗隔离（[dp_fp32_round.v](../../../../verilog/arithmetic/dp_fp32_round.v)）**：`in_special` 直接传入 `dp_fp32_round`，一方面在 `|in_special` 时将 `magnitude` 隔离清零以阻断 LZD/移位器无效翻转，另一方面在模块出口直接按 `in_special`（`11=qNaN`, `01=+Inf`, `10=-Inf`, `00=finite_result`）输出完整的 IEEE-754 FP32 结果；`dp_top` 出口仅保留 1 级 `r7_is_int8` 选择。
