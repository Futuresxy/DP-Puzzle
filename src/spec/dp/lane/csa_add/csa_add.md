> 功能：详述 Lane S4 级扁平 4:2+3:2 CSA 压缩、唯一 CPA 求值、统一 2-bit 坐标左移（含 HiF4 e2 融合）与 S4 输出寄存器边界；范围：Full 全精度 S4 架构及 QE/Q/E 三类专用化裁剪对照；版本：v2.0；修改时间：2026-12-02 14:30:00 +08:00；对应代码：[dp_lane.v](../../../../verilog/lane/dp_lane.v)、[dp_csa_4to2.v](../../../../verilog/arithmetic/dp_csa_4to2.v)、[dp_csa_3to2.v](../../../../verilog/arithmetic/dp_csa_3to2.v)、[dp_lane_qe.v](../../../../verilog/lane/dp_lane_qe.v)、[dp_lane_q.v](../../../../verilog/lane/dp_lane_q.v)、[dp_lane_e.v](../../../../verilog/lane/dp_lane_e.v)、[dp_lane_e_shift.v](../../../../verilog/lane/dp_lane_e_shift.v)。

# Lane S4 扁平 CSA 求和树与坐标移位（CSA Reduction & Coordinate Shift）

S4 是 Lane 的最后一级流水（E 专用 Lane 中提前至 S3），将 4 个 28-bit 叶子与 3-bit 延迟进位 `r3_cin_sum` 经**扁平压缩树 + 唯一 CPA** 合并为单个 30-bit 补码部分和，并做**统一 0/1/2-bit 常量拼接左移**后输出至 Group 级。

---

## 1. Full 全精度 S4 电路架构（`dp_lane`）

### 1.1 数据流与单 CPA 架构

```text
S3 寄存输出: r3_aligned_leaves[4×28b], r3_cin_sum[2:0], r3_hif4_exponent[1:0], r3_ctrl
   │
   ├── 1) 符号扩展至 30-bit (LANE_SOP_W = LEAF_W + 2 = 30)
   │      leaf0_ext .. leaf3_ext = {{2{leaf[27]}}, leaf[27:0]}
   │      cin_term               = r3_is_int8 ? {15'd0, r3_cin_sum, 12'd0} : {27'd0, r3_cin_sum}
   │
   ├── 2) 扁平压缩树（零进位链）
   │      ├── dp_csa_4to2 (W=30): (leaf0_ext, leaf1_ext, leaf2_ext, leaf3_ext) ─▶ (csa42_sum, csa42_carry)
   │      └── dp_csa_3to2 (W=30): (csa42_sum, csa42_carry, cin_term)           ─▶ (csa32_sum, csa32_carry)
   │
   ├── 3) 唯一 30-bit CPA（全 Lane S3–S4 仅此 1 条宽进位链！）
   │      lane_sum_d[29:0] = $signed(csa32_sum + csa32_carry)
   │
   ├── 4) 统一 0/1/2-bit 常量拼接左移（零桶形移位器，仅 3-to-1 MUX）
   │      s3_lane_shift = r3_is_hif4                ? r3_hif4_exponent (0..2) :
   │                      (r3_is_tf32 | r3_is_e2m1) ? 2'd2 :
   │                      (r3_is_fp16 | r3_is_bf16) ? 2'd1 :
   │                                                  2'd0;
   │      lane_sop_d    = (shift==2) ? {lane_sum_d[27:0], 2'b00} :
   │                      (shift==1) ? {lane_sum_d[28:0], 1'b0}  : lane_sum_d;
   │
   ▼  【S3 → S4 粗粒度输出寄存器边界】（3 个 DFF 实例）
   out_valid (1 FF) | ff_s3_s4_sop_hi (18 FF, 常开) | ff_s3_s4_sop_lo (16 FF, ~r3_is_e)
```

### 1.2 关键硬件设计要点

1. **为什么用 `4:2 CSA + 3:2 CSA + 唯一 30b CPA`？**
   - 传统二叉树需要 2 层共 3 个宽 CPA（29b + 29b + 30b），并且 S3 还要 4 个 28b 补码加法器（合计 7 条宽进位链）；
   - 本设计将 S3 负号 `+1` 延迟成 3-bit `cin_sum` 直接送进 S4 的 `3:2 CSA`，整个 S3–S4 合并压缩只需 **2 级门延迟的 CSA + 1 个 30-bit CPA**，极大优化面积与 1.41 GHz 时序。
2. **为什么要在 CPA 后做统一 0/1/2-bit 左移？**
   - **消除高位冗余符号位、统一高有效位对齐**：
     - S4 进 CSA 前统一按最大 4 项并行度补 2 位符号位（28b→30b），但 TF32 每 Lane 仅 1 项（多 2 位冗余符号）、FP16/BF16 仅 2 项（多 1 位冗余符号）；CPA 后左移 **2 bit**（TF32）或 **1 bit**（FP16/BF16）移除冗余符号位，使高有效位对齐至容器高位（`S1 I2 F27` / `S1 I3 F26`），同时省去 S4 进 CSA 前的多路补位 MUX；
     - Q / INT8 每 Lane 满 4 项（用满 2b 进位增长），移位 **0 bit**。
   - **统一融合 HiF4 `e2` 与 MXFP4/NVFP4 坐标**：
     - S3 中 MXFP4/NVFP4 与 HiF4 共用同一套零 MUX 连线 `{{2{sign}}, pair_sum[9:0], 16'd0}`，因此在 S4 4 项求和后两者都落在 `[27:16]`、`[29:28]` 为 2 位冗余符号；CPA 后 MXFP4/NVFP4 固定左移 **2 bit**、HiF4 左移 `e2_a + e2_b ∈ {0, 1, 2}`，**同一组 3-to-1 常量拼接**直接将三者精确对齐到完全一致的 `S1 I9 F20` 坐标（高 14-bit `[29:16]` 为 `S1 I9 F4`，低 16-bit 恒 0）！
3. **S4 输出定标总表（`P = LOCAL_W - 2`，默认 `LOCAL_W = 27 -> P = 25, LANE_SOP_W = 30`，每行均满足 `S + I + F = 30`）**：

| 精度族 | S4 左移量 | `S` | `I` | `F`（参数化 / `P=25`） | 实际有效位区间与低位补零 |
|---|---|---|---|---|---|
| **TF32** | `2` | 1 | 2 | `P+2` / **27** | `[29:2]` 有效，`[1:0] = 2'b00` |
| **FP16 / BF16** | `1` | 1 | 3 | `P+1` / **26** | `[29:1]` 有效，`[0] = 1'b0` |
| **MXFP8 / MXFP6** | `0` | 1 | 4 | `P` / **25** | `[29:0]` 全 30b 有效 |
| **MXFP4 / NVFP4** | `2` | 1 | 9 | `P-5` / **20** | 高 14b `[29:16]` 为 `S1 I9 F4`，低 16b `[15:0] = 16'd0` |
| **HiF4 (`e2` 融合后)** | `e2_a + e2_b` (`0..2`) | 1 | 9 | `P-5` / **20** | 高 14b `[29:16]` 为 `S1 I9 F4`，低 16b `[15:0] = 16'd0` |
| **INT8** | `0` | 1 | 17 | `P-13` / **12** | 高 18b `[29:12]` 为 `S1 I17 F0`，低 12b `[11:0] = 12'd0` |

### 1.3 S3→S4 粗粒度输出寄存器（`dp_lane.v`）

- `ff_s3_s4_valid`（1 FF `DFFRU`）；
- `ff_s3_s4_sop_hi`（18 FF `DFFE`，使能 `r3_en`）：打包 `lane_sop_d[29:16]`（14b）+ `r3_is_e`（1b）+ `r3_all_products_negative`（1b）+ `r3_special_flags`（2b）；
- `ff_s3_s4_sop_lo`（16 FF `DFFE`，使能 `r3_en & ~r3_is_e`）：`lane_sop_d[15:0]`，在 FP4 模式下整组关断，读端置 0。

---

## 2. 专用化 Lane 的 S4 裁剪对照（QE / Q / E）

| 维度 | Full (`dp_lane`) | QE (`dp_lane_qe`) | Q (`dp_lane_q`) | E (`dp_lane_e`, 在 S3 执行) |
|---|---|---|---|---|
| **RTL 入口** | [dp_lane.v](../../../../verilog/lane/dp_lane.v) | [dp_lane_qe.v](../../../../verilog/lane/dp_lane_qe.v) | [dp_lane_q.v](../../../../verilog/lane/dp_lane_q.v) | [dp_lane_e.v](../../../../verilog/lane/dp_lane_e.v)<br>[dp_lane_e_shift.v](../../../../verilog/lane/dp_lane_e_shift.v) |
| **压缩树结构** | 30b `4:2 CSA` + 30b `3:2 CSA` | 30b `4:2 CSA` + 30b `3:2 CSA` | 30b `4:2 CSA` + 30b `3:2 CSA` | **12b `4:2 CSA`（无 `3:2 CSA`，因为无 `cin_sum`！）** |
| **CPA 位宽** | **30-bit** | **30-bit** | **30-bit** | **12-bit**（缩窄 60%！） |
| **`cin_term` 移位** | 2-to-1（bit 0 或 INT8 bit 12） | 固定 bit 0（裁掉 INT8 分支） | 固定 bit 0 | **完全裁剪（0 逻辑）** |
| **CPA 后坐标左移** | 3-to-1（TF32/FP16/BF16/E/HiF4） | 3-to-1（仅 E=2 / HiF4=e2 / Q=0） | **完全裁剪（0 MUX，恒移 0）** | 独立 12b→14b 常量拼接 [dp_lane_e_shift.v](../../../../verilog/lane/dp_lane_e_shift.v) |
| **输出宽度与 FF** | 30b SOP + 4b ctrl（35 FF，2 段门控） | 30b SOP + 4b ctrl（35 FF，2 段门控） | 30b SOP + 3b ctrl（34 FF，单 DFFE） | **14b SOP (`S1I9F4`) + 1b all_neg（仅 16 FF！）** |

### 各专用版本的裁剪要点
1. **QE (`dp_lane_qe`)**：保留 30-bit `4:2 + 3:2 CSA + CPA` 与 2 段输出门控，删掉 INT8 的 `cin_term` bit-12 移位与 T/H 的左移条件（仅保留 `HiF4 -> e2_sum`、`MX/NV -> 2`、`Q -> 0`）。
2. **Q (`dp_lane_q`)**：彻底删掉 CPA 后的 3-to-1 左移 MUX 以及输出端 2 段门控，CPA 结果直接进单个 33-bit DFFE 输出 `S1 I4 F25`。
3. **E (`dp_lane_e`)**：裁剪幅度最大——因为 S2 产出的 4 个 Pair 已经是精确 10-bit 补码（无 `cin_sum`），所以**删掉整层 `3:2 CSA`**，仅用 **12-bit `4:2 CSA` + 12-bit CPA**，再经 [dp_lane_e_shift.v](../../../../verilog/lane/dp_lane_e_shift.v) 做 12b→14b 符号扩展左移（0/1/2b）输出 `S1 I9 F4`（14-bit，仅 16 FF），相比 Full Lane 的 S4 逻辑面积缩减超过 65%。
