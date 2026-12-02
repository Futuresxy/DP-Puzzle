> 功能：详述 Lane S3 级异构位宽局部移位对齐、FP4 8→4 融合 Pair 旁路、INT8 直通旁路、1 级 XOR 延迟反码与 S3 寄存器边界；范围：Full 全精度 S3 架构（`dp_lane_align`, `QE_ONLY=0`）及 QE/Q/E 三类专用化裁剪对照；版本：v2.0；修改时间：2026-12-02 14:30:00 +08:00；对应代码：[dp_lane_align.v](../../../../verilog/lane/dp_lane_align.v)、[dp_rtz_shift.v](../../../../verilog/arithmetic/dp_rtz_shift.v)、[dp_lane.v](../../../../verilog/lane/dp_lane.v)、[dp_lane_qe.v](../../../../verilog/lane/dp_lane_qe.v)、[dp_lane_q.v](../../../../verilog/lane/dp_lane_q.v)、[dp_lane_e.v](../../../../verilog/lane/dp_lane_e.v)。

# Lane S3 局部对齐与旁路架构（Local Alignment, FP4 Pair & Ones'-Complement）

S3 的核心职责是：**将 S2 寄存的异构格式乘积统一整理为 4 个对齐后的 28-bit 带符号叶子（`out_leaves[4×28b]`）**，以及一个 3-bit 延迟进位和 `out_cin_sum`（`0..4`），供 S4 的 4 叶子 CSA 求和树统一规约。

---

## 1. Full 全精度 S3 电路架构（`dp_lane_align`, `QE_ONLY=0`）

### 1.1 三条并行旁路与出口合流

[dp_lane_align.v](../../../../verilog/lane/dp_lane_align.v) 内部按 4 个槽位（`pair_index = 0..3`）并行展开，包含**三条相互独立的组合数据通路**，只在最末端用 1 级 2-to-1 MUX 合流：

```text
S2 寄存输出: r2_p0[21:0], r2_p1[21:0], r2_p2[14:0], r2_p3[14:0], r2_e_hi[31:0],
             r2_e0..e3, r2_group_anchor, r2_product_negative[7:0], r2_product_active[3:0]
   │
   ├── 路径 A【T / H / Q 浮点移位对齐】（真正走 dp_rtz_shift）
   │      ├── Slot 0 (THQ): 静态 MSB 左对齐至 22b ─▶ dp_rtz_shift(IN_W=22, SHIFT_W=9, W=27)
   │      ├── Slot 1 (HQ) : 静态 MSB 左对齐至 22b ─▶ dp_rtz_shift(IN_W=22, SHIFT_W=9, W=27)
   │      ├── Slot 2 (Q)  : 窄输入 8b             ─▶ dp_rtz_shift(IN_W=8,  SHIFT_W=6, W=27)
   │      └── Slot 3 (Q)  : 窄输入 8b             ─▶ dp_rtz_shift(IN_W=8,  SHIFT_W=6, W=27)
   │      └─▶ 1 级 XOR 反码（~{1'b0, shifted}）+ 导出 leaf_cin[i] = sign_en
   │
   ├── 路径 B【INT8 旁路】（不经过移位器）
   │      └─▶ 4 × 15-bit 无符号幅值高位对齐至 [27:12]，低 12b 恒为 0
   │      └─▶ 仅对高 16b [27:12] 做 1 级 XOR 反码 + 导出 leaf_cin[i]（S4 注入到 bit 12）
   │
   ├── 路径 C【E / FP4 8→4 融合 Pair 旁路】（不经过移位器，消耗 r2_e_hi）
   │      └─▶ 4 个 10-bit 融合加减器直接算精确补码 Pair 和：
   │          Pair0 = ±p0±p1, Pair1 = ±p2±p3, Pair2 = ±e4±e5, Pair3 = ±e6±e7
   │      └─▶ 高位 2b 符号扩展 + 低位 16b 补零 ─▶ 直接形成精确补码叶子（leaf_cin = 0）
   │
   ▼  出口合流: select_pair ? pair_leaf : ones_comp_leaf；4-bit popcount 得 cin_sum_d[2:0]
   │
   ▼  【S2 → S3 粗粒度寄存器边界】（10 个 DFF 实例）
   r3_aligned_leaves[4×28b]（每叶 2 段门控：高 12b + 低 16b）+ r3_ctrl（12 FF）
```

### 1.2 四项核心电路优化

1. **异构输入位宽移位器（Specialized `IN_W`）**：
   - `Slot 0 / 1` 需承载 TF32/FP16/BF16，实例化 `IN_W=22, SHIFT_W=9` 的 `dp_rtz_shift`；
   - `Slot 2 / 3` 永远只跑 Q 格式（8-bit 乘积、6-bit 指数），实例化 **`IN_W=8, SHIFT_W=6`** 的窄移位器，相比 4 路全 22b 移位器大幅削减桶形移位器 MUX 面积；
   - **零动态左移**：所有格式通过纯连线静态 MSB 对齐到 `LOCAL_W-1`（`TF32/FP16` 占 `[21:0]`，`BF16` 放 `[21:6]`，`Q` 放 `[21:14]`），彻底消除可变左移位器。
2. **FP4 8→4 单加法器融合 Pair（Single-Adder Fused `±a ± b`）**：
   - 为把 8 个 8-bit FP4 乘积压进 S4 的 4 叶子 CSA 树，使用恒等式：
     $$(\pm a) + (\pm b) = (a \oplus \text{neg}_a) + (b \oplus \text{neg}_b) + \{(\text{neg}_a \land \text{neg}_b),\; (\text{neg}_a \oplus \text{neg}_b)\}$$
   - 仅用 **4 个 10-bit 加法器**（而非 8 个独立 9-bit 补码取反器 + 4 个加法器）一步得到精确 10-bit 补码 `pair_sum`，因此 E 路径 `leaf_cin = 0`。
3. **1 级 XOR 延迟反码（Delayed Ones'-Complement）**：
   - T/H/Q 与 INT8 在 S3 **不做** 4×28-bit 补码 `+1` 加法器，负数只过 1 级 XOR 反相器，并将 4 个负号位汇总为 3-bit `cin_sum_d`（`0..4`），延迟到 S4 顺手塞进 `3:2 CSA` 免费吸收。
   - **INT8 低 12b 保零技巧**：INT8 只对有效高 16b `[27:12]` 取反，低 12b 保持 `12'd0`（不翻成 `12'hFFF`），既保持低位零翻转节能，又让 S4 把 `cin_sum` 注入到 bit 12 即可完美还原补码。
4. **各类格式补位对齐至统一 28-bit 叶子（`LEAF_W = LOCAL_W + 1 = 28, P = LOCAL_W - 2 = 25`）**：

   为使全部 11 种格式共用 S4 同一套 4 输入 CSA 树，S3 出口将所有格式按高位对齐补成统一的 **28-bit 有符号叶子 `out_leaves[27:0]`**：

| 精度族 | 原始位宽与格式 | 补位拼接方式（如何拼成 28-bit `leaf[27:0]`） | S3 叶子 `S.I.F` | 有效位区间 | 低位补零 | `cin_sum` 注入位 |
|---|---|---|---|---|---|---|
| **TF32 / FP16 / BF16 / Q** | `shifted[26:0]`（`U27: I2 F25`） | 高位补 1-bit 符号 `1'b0` 变 28b，负数经 1 级 XOR 取反：<br>`sign_en ? ~{1'b0, shifted[26:0]} : {1'b0, shifted[26:0]}` | `S1 I2 F25`（反码） | `[27:0]` 全 28b | 无 | bit 0 |
| **INT8（旁路）** | `int_mag_15[14:0]`（`U15: I15 F0`） | 高位补 1-bit 符号 `1'b0` 变 16b，仅对高 16b 取反，**低位补 12 个 0**（`LOCAL_W-15=12`）：<br>`{(sign_en ? ~{1'b0, int_mag_15} : {1'b0, int_mag_15}), 12'd0}` | `S1 I15 F12`（高 16b 反码） | `[27:12]` 高 16b（`S1I15F0`） | `[11:0]` 恒 `12'd0` | bit 12 |
| **MXFP4 / NVFP4（Pair 旁路）** | `pair_sum[9:0]`（`S1 I7 F2` 补码） | **高位符号扩展 2 位**（`[27:26]`，与 HiF4 共用零 MUX 连线），**低位补 16 个 0**（`LEAF_W-12=16`）：<br>`{{2{pair_sum[9]}}, pair_sum[9:0], 16'd0}` | `S1 I9 F18`（精确补码） | `[27:16]` 高 12b | `[15:0]` 恒 `16'd0` | `0`（无进位） |
| **HiF4（Pair 旁路）** | `pair_sum[9:0]`（`S1 I5 F4` 补码） | **高位符号扩展 2 位**（`[27:26]`，为 S4 `e2` 左移预留保护位），**低位补 16 个 0**：<br>`{{2{pair_sum[9]}}, pair_sum[9:0], 16'd0}` | `S1 I7 F20`（精确补码） | `[27:16]` 高 12b | `[15:0]` 恒 `16'd0` | `0`（无进位） |

### 1.3 S2→S3 粗粒度寄存器边界（`dp_lane.v`）

- `ff_s2_s3_valid`（1 FF `DFFRU`）+ `ff_s2_s3_ctrl`（12 FF `DFFE`：`datatype + all_neg + hif4_e2 + cin_sum + special`）。
- 4 个叶子寄存器各自按 **2 段粗粒度门控**（与 `dp_lane_qe` 完全一致）：
  - `ff_s2_s3_leaf_hi`（12 FF，`[27:16]`）：使能 `r2_en & s2_leaf_active`（TF32 仅开叶 0，FP16/BF16 仅开叶 0..1，Q/E/INT8 全开 4 叶）；
  - `ff_s2_s3_leaf_lo`（16 FF，`[15:0]`）：使能 `r2_en & s2_leaf_active & ~r2_is_e`（FP4 模式下彻底关断全部 4×16 = 64 FF）。

---

## 2. 专用化 Lane 的 S3 裁剪对照（QE / Q / E）

| 维度 | Full (`dp_lane`) | QE (`dp_lane_qe`) | Q (`dp_lane_q`) | E (`dp_lane_e`) |
|---|---|---|---|---|
| **RTL 入口** | [dp_lane_align.v](../../../../verilog/lane/dp_lane_align.v) (`QE_ONLY=0`) | [dp_lane_align.v](../../../../verilog/lane/dp_lane_align.v) (`QE_ONLY=1`) | [dp_lane_q.v](../../../../verilog/lane/dp_lane_q.v) | [dp_lane_e.v](../../../../verilog/lane/dp_lane_e.v) |
| **移位器配置** | 2×`IN_W=22, SHIFT_W=9` +<br>2×`IN_W=8, SHIFT_W=6` | **4×`IN_W=8, SHIFT_W=6`**（静态裁掉 2 个 22b 大移位器） | **4×`IN_W=8, SHIFT_W=6`**（直接内联） | **0 个移位器**（整级 S3 对齐完全不存在！） |
| **INT8 旁路** | 保留 | **静态裁剪** | **无** | **无** |
| **FP4 Pair 旁路** | 保留（S3 内 4×10b 加法器） | 保留（S3 内 4×10b 加法器） | **无** | **已前移至 S2**（S3 直接做 CSA+CPA 规约） |
| **S3 叶子寄存器** | 4×(12b + 16b) 2 段门控 + 12b ctrl（125 FF） | 4×(12b + 16b) 2 段门控 + 12b ctrl（125 FF） | 1 个打包 DFFE：4×28b + 6b sideband（**119 FF**） | **无 S3 叶子寄存器**（S3 直接输出 14-bit `out_sop`） |

### 各专用版本的裁剪要点
1. **QE (`QE_ONLY=1`)**：复用同一个 `dp_lane_align.v`，但参数 `QE_ONLY=1` 将 Slot 0/1 的移位器也全部缩为 `IN_W=8, SHIFT_W=6`（综合工具自动裁掉 19 个恒零低位输入），同时彻底删掉 INT8 路径和 22b MSB 对齐 MUX。
2. **Q (`dp_lane_q`)**：去掉 FP4 Pair 旁路与合流 MUX，仅保留 4 个最简 `IN_W=8, SHIFT_W=6` 移位器 + XOR 反码 + `cin_sum`，S3 寄存器合并为 1 个 118-bit DFFE。
3. **E (`dp_lane_e`)**：**整个对齐级被彻底消除**——Pair 融合已并入 S2，原本 S4 的 CSA+CPA 提前到 S3 执行，因此 E Lane 仅 3 级流水即可输出 14-bit 精确和，由 Group 级补 1 拍对准 4 级流水节拍。
