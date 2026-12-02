> 功能：详述 S6 全局对齐、参与掩码屏蔽、单核位反转双向移位器（`dp_bidir_shift`）、累加器 `C` 单向右移及延迟反码的设计思路与硬件实现；范围：S5→S6 顶层全局对齐（`dp_global_align` + `dp_bidir_shift`）；版本：v2.0.1；修改时间：2026-12-02 22:44:45 +08:00；对应代码：[dp_global_align.v](../../../../verilog/top/common/dp_global_align.v)、[dp_bidir_shift.v](../../../../verilog/arithmetic/dp_bidir_shift.v)、[dp_rtz_shift.v](../../../../verilog/arithmetic/dp_rtz_shift.v)、[dp_c_unpack.v](../../../../verilog/unpack/dp_c_unpack.v)、[dp_top.v](../../../../verilog/top/dp_top.v)。

# S6 全局对齐与单核双向移位架构（Global Alignment & Bidirectional Shift）

S6 位于所有 Group（S5）与最终求和树（S7）之间，负责将 **`TOTAL_GROUPS` 个异构 Group Token** 以及 **累加器 `C`（FP32 / INT32）** 共 `N = TOTAL_GROUPS + 1` 个源，统一对齐到同一个全局指数基准 `E_max` 与统一的 `GLOBAL_W = 37`（`GLOBAL_MAG_W = 36` + 1b 符号）定点数窗口中。

---

## 1. S5→S6 数据流总览

```text
S5 汇聚输入 (N = TOTAL_GROUPS + 1 个源):
  ├── Source 0 .. TOTAL_GROUPS-1 : 各 Group S5 Token (30b幅值低位补6个0 -> 36b, anchor, compare_exp, neg, sp)
  ├── Source N-1 (累加器 C)       : FP32 24b尾数高对齐补12个0 -> 36b (anchor=compare_exp); INT32 直接32b补码旁路
  └── in_source_active[N-1:0]    : 异构配比参与掩码 (Base常开, QE开Q|E, Q开Q, E开E, C常开)
   │
   ├── 1) 参与屏蔽 + 2-bit 特殊值 OR 归约
   │      out_special = OR_{i active} (in_special[i])   // 00=有限, 01=+Inf, 10=-Inf, 11=NaN
   │
   ├── 2) 全局最大指数 E_max 竞选 (W=10)
   │      仅对参与的有限非零浮点源比较 compare_exp ─▶ out_anchor (E_max)
   │      N≤5 并行比较并预计算移位差值，N>5 使用 MAX 树
   │
   ├── 3) 差异化移位对齐 (全部对齐到 I1 F35 的 36-bit 无符号坐标 1.xxx...)
   │      ├── Group 源 (0..N-2): net_shift = raw_anchor - E_max ─▶ dp_bidir_shift (单核位反转双向移位)
   │      └── 累加器 C (N-1)   : c_rshift  = E_max - c_anchor   ─▶ dp_rtz_shift (IN_W=24 单向右移)
   │
   ├── 4) 1 级 XOR 延迟反码 + 进位统计
   │      signed_leaf = eff_negative ? ~{1'b0, mag36} : {1'b0, mag36}   // 37-bit (GLOBAL_W)
   │      out_cin_sum = popcount(negate_cin)                            // 延迟至 S7 CSA 免费吸收
   │      (INT8 模式下 Group 直通对齐整数槽位, C 走 32-bit 补码直通, negate_cin[C]=0)
   │
   ▼  【S5 → S6 寄存器边界 (dp_top.v)】
   per-source 37-bit DFFE (非活跃扩展组时钟门控关断 + 读端强制置 0) + r6_cin_sum + r6_common + r6_special
```

---

## 2. 核心设计思路与关键电路技巧

### 2.1 为什么 Group 用“双指数 + 单次双向移位”，而不在 S5 先归一化？

- **传统做法的浪费**：如果每个 Group 在 S5 先用 30-bit 左移位器把前导零 `z` 移掉变成 `1.xxxx`，再在 S6 用 36-bit 右移位器按 `E_max - compare_exp` 对齐，每个 Group 都要付出 **2 个宽桶形移位器** 的面积与功耗。
- **v2.0 的合并思想**：
  1. S5 只做无加法器前导零计数 `dp_lzd`，同时吐出未移位容器的 MSB 指数 `out_anchor`（`A_raw`）和扣掉前导零的真实指数 `out_compare_exp = A_raw - z`；
  2. S6 用 `out_compare_exp` 竞选不受前导零污染的全局 `E_max`；
  3. S6 计算单次净移位量 `net_shift = raw_anchor - E_max`：
     - **胜出组**（`E_max = raw_anchor - z`）：`net_shift = +z > 0` → 左移 `z` 位直接消前导零并顶格对齐；
     - **较小指数的组**（`raw_anchor < E_max`）：`net_shift < 0` → 右移 `E_max - raw_anchor` 位直接对齐；
     - **跨界组**（`raw_anchor > E_max > compare_exp`）：`net_shift > 0` → 左移恰好的位数，同时完成部分消前导零与对齐。
  - 从而**彻底砍掉全芯片 S5 的 `TOTAL_GROUPS` 个 30-bit 归一化桶形移位器**！

### 2.2 比较与移位控制

Base Group 与 C 的有限非零标志在 S5 寄存。对于 `N≤5`，S6 并行比较指数，并为每个源预先计算每个候选的位移方向和距离。胜者信号同时选择最大指数和移位控制。对于 `N>5`，S6 由分层树输出的最大指数计算各源的位移量。

### 2.3 单核位反转双向移位器（[dp_bidir_shift.v](../../../../verilog/arithmetic/dp_bidir_shift.v)）

为避免在 S6 里为“左移”和“右移”分别实例化两套 36-bit 桶形移位器，[dp_bidir_shift.v](../../../../verilog/arithmetic/dp_bidir_shift.v) 利用恒等式：
$$x \ll k \;=\; \text{reverse}\big(\,\text{reverse}(x) \gg k\,\big)$$
- 内部**只实例化 1 个 36-bit `dp_rtz_shift` 右移核**；
- 根据 `left_direction = ~in_net[NET_W-1]` 提取绝对移位量 `shift_amount = |in_net|`；
- 左移时在输入端与输出端各加一级纯连线位反转（0 门延迟）+ 2-to-1 选择器，**直接省去一半桶形移位器面积**。

### 2.4 累加器 `C` 为什么只需要 24-bit 单向右移？

- `dp_c_unpack` 解码出的 FP32 尾数 `r5_c_mag24` 已经高位对齐（正规数首位必为 `1`，`z = 0`；次正规数在 S5 归一化并调整指数），因此全局竞选结果恒满足 `E_max ≥ c_anchor`；
- 故 `C` 通道（`source_index == N - 1`）**永远不会左移**，只需实例化一个窄输入 **`IN_W = 24` 的单向 `dp_rtz_shift`**，且直接省去 `C` 侧的 LZD 与双向反转 MUX。

### 2.5 异构配比屏蔽与 INT8 零污染旁路

- **异构扩展组屏蔽（`in_source_active`）**：例如 `T8H16Q32E256`（4 Base + 12 E）运行 TF32/FP16/BF16/Q 时，12 个 E-Group 的 `in_source_active = 0`：
  1. 在 S6 组合逻辑内：`source_active = 0`（退出 `E_max`）、特殊值贡献清 0、`leaf = 0`、`negate_cin = 0`。S7 负零归约对非参与源取中性元 `1'b1`。
  2. 在 S6 寄存器边界：12 个 E-Group 对应的 37-bit 叶子触发器**时钟门控关断**，读端经 `s6_source_active` 钳位为常量 `0`，确保 S7 CSA 对应子树零翻转。
- **INT8 + INT32 旁路与精确位对齐（默认 `GROUP_MAG_W=30, GLOBAL_MAG_W=36, INT_GROUP_F=12, INT_GLOBAL_F=4`）**：
  - Group S5 输出的 `group_align_magnitude[29:0]` 采用 **`18 + 12` 布局**（高 18b `[29:12]` 为无符号组整数幅值，低 12b `[11:0]` 恒 0）。
  - 在 `dp_top` 送入 `dp_global_align` 前，INT8 **不会**像浮点一样直接低位补 6 个 0，而是按固定连线 `(mag >> INT_GROUP_F) << INT_GLOBAL_F` 重排为 **前补 14 个 0 + 18b 幅值 + 后补 4 个 0**：
    - **Group 源（36b→37b）**：`source_magnitude[35:0] = {14'd0, group_align_magnitude[29:12], 4'd0}`，绕过 `dp_bidir_shift` 后经 1 级 XOR 反码（+`cin`）输出 37-bit `out_leaves[36:0]`；
    - **累加器 `C`（INT32，37b）**：`c_int_leaf[36:0] = {in_c_int[31], in_c_int[31:0], 4'd0}`，直接以 32-bit 补码旁路进入槽位 `N - 1`（`negate_cin[N-1] = 0`，省去 2 个 32-bit 补码取反器）；
  - 由此 Group 的 18-bit 整数（`[21:4]`）与 `C` 的 32-bit 整数（`[35:4]`）的 **LSB（权重 $2^0$）精准对齐在 `bit 4`**；经 S7 CSA+CPA 求和后，低 4 位 `[3:0]` 精确归零（门控关断），S8 直接截取 **`r7_sum[INT_GLOBAL_F +: 32]`（即 `r7_sum[35:4]`）** 输出精确 INT32 结果。

### 2.6 S6 延迟反码（与 Lane S3 一脉相承）

- 负数源在 S6 不做 `N` 条 37-bit 补码 `+1` 进位链，仅做 **1 级 XOR 按位取反**（`~{1'b0, mag36}`），并将所有负号位汇总为 `CIN_W`-bit 的 `out_cin_sum`，交由 S7 平衡 CSA 树免费吸收，显著压缩 S6 关键路径延迟与面积。
