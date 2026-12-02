> 功能：详述 Lane S2 级尾数乘法器复用、指数相加、4-way 局部 MAX 与 S2 粗粒度寄存器边界；范围：Full 全精度 S2 架构及 QE/Q/E 三类专用化裁剪对照；版本：v2.0；修改时间：2026-12-02 14:30:00 +08:00；对应代码：[dp_lane.v](../../../../verilog/lane/dp_lane.v)、[dp_mantissa_bank.v](../../../../verilog/lane/dp_mantissa_bank.v)、[dp_mul_unit.v](../../../../verilog/lane/dp_mul_unit.v)、[dp_exponent_bank.v](../../../../verilog/lane/dp_exponent_bank.v)、[dp_max_tree.v](../../../../verilog/arithmetic/dp_max_tree.v)、[dp_qe_product_bank.v](../../../../verilog/lane/dp_qe_product_bank.v)、[dp_lane_qe.v](../../../../verilog/lane/dp_lane_qe.v)、[dp_lane_q.v](../../../../verilog/lane/dp_lane_q.v)、[dp_lane_e.v](../../../../verilog/lane/dp_lane_e.v)。

# Lane S2 乘法、指数加与组内 MAX（Multiply, Exp-Add & Local MAX）

S2 完成所有元素级的**无符号尾数相乘**与**指数相加**，并在同一拍内完成 4-way 局部指数 `MAX` 与 Group 级 2-Lane `group_max` 交互，随后经粗粒度精度门控寄存器边界送入 S3。

---

## 1. Full 全精度 S2 电路架构（`dp_lane`）

### 1.1 S2 整体数据流

```text
S1 寄存输出: a/b_mantissas[31:0], a/b_exponents[19:0], r1_product_active[3:0], r1_product_negative[7:0]
   │
   ├── 1) 尾数乘法阵列 (dp_mantissa_bank): 2×dp_mul_unit (8 个物理叶单元)
   │      └─▶ 106-bit 紧凑逻辑槽位: p0[21:0], p1[21:0], p2[14:0], p3[14:0], p_e_hi[31:0]
   │
   ├── 2) 指数加法阵列 (dp_exponent_bank): 2×8b 宽加 + 2×5b 窄加 (E/INT8 全隔离)
   │      └─▶ 30-bit 紧凑指数和: e0[8:0], e1[8:0], e2[5:0], e3[5:0]
   │      └─▶ HiF4 共享 e2 旁路: 2-gate 半加器 hif4_e2_sum_d = a_exp[0] + b_exp[0] (0..2)
   │
   ├── 3) 4-way 局部指数 MAX (dp_max_tree, N=4, W=10):
   │      ├─▶ E / INT8 下 active 清 0 旁路比较树
   │      └─▶ out_candidate[8:0] ──▶ Group 2-Lane 比较器 ──▶ in_group_max[8:0] 返回本 Lane
   │
   ▼  【S1 → S2 粗粒度 ICG 寄存器边界】（8 个 DFF 桶，每桶 12–38 FF，总 167 FF）
   r2_p0..r2_p3, r2_e_hi, r2_e0..r2_e3, r2_group_anchor, r2_hif4_exponent, r2_product_negative, r2_ctrl
```

---

## 2. 尾数乘法器复用（`dp_mantissa_bank` + 2×`dp_mul_unit`）

[dp_mantissa_bank.v](../../../../verilog/lane/dp_mantissa_bank.v) 将两个 16-bit Atom 分别送入两个完全相同的 [dp_mul_unit.v](../../../../verilog/lane/dp_mul_unit.v)（`Bank 0`、`Bank 1`），全 Lane 共 **8 个物理无符号乘法叶单元**（每 Bank 含 `HH(8×8)`、`HL(8×4)`、`LH(4×8)`、`LL(4×4)` + 共享 12b 加法器 + 18b 加法器）。

### 2.1 全精度 8 叶单元按精度复用总表

表中 `0 (隔离)` 表示输入被门控钳位为 `0`，消除无效动态翻转。

| 精度与并行度 | `B0_HH (8×8)` | `B0_HL (8×4)` | `B0_LH (4×8)` | `B0_LL (4×4)` | `B1_HH (8×8)` | `B1_HL (8×4)` | `B1_LH (4×8)` | `B1_LL (4×4)` | 逻辑输出落位 |
|---|---|---|---|---|---|---|---|---|---|
| **TF32 (1×`11×11`)** | `T0_hi×T0_hi` | `T0_hi×T0_lo` | `T0_lo×T0_hi` | `T0_lo×T0_lo` | `0 (隔离)` | `0 (隔离)` | `0 (隔离)` | `0 (隔离)` | `T0 -> p0[21:0]` |
| **FP16 (2×`11×11`)** | `H0_hi×H0_hi` | `H0_hi×H0_lo` | `H0_lo×H0_hi` | `H0_lo×H0_lo` | `H1_hi×H1_hi` | `H1_hi×H1_lo` | `H1_lo×H1_hi` | `H1_lo×H1_lo` | `H0 -> p0[21:0]`<br>`H1 -> p1[21:0]` |
| **BF16 (2×`8×8`)** | **`H0 (8×8)`** | `0 (隔离)` | `0 (隔离)` | `0 (隔离)` | **`H1 (8×8)`** | `0 (隔离)` | `0 (隔离)` | `0 (隔离)` | `H0 -> p0[15:0]`<br>`H1 -> p1[15:0]` |
| **Q: FP8/6 (4×`4×4`)** | `0 (隔离)` | `0 (隔离)` | **`Q1 (4×4)`** | **`Q0 (4×4)`** | `0 (隔离)` | `0 (隔离)` | **`Q3 (4×4)`** | **`Q2 (4×4)`** | `Q0..Q3 -> p0..p3[7:0]` |
| **INT8 (4×`8×8`)** | **`I0 (8×8)`** | `I1×I1_lo4` | `I1_hi4×I1` | `0 (隔离)` | **`I2 (8×8)`** | `I3×I3_lo4` | `I3_hi4×I3` | `0 (隔离)` | `I0..I3 -> p0..p3[14:0]` |
| **E: FP4 (8×`4×4`)** | **`E0 (4×4)`** | **`E1 (4×4)`** | **`E2 (4×4)`** | **`E3 (4×4)`** | **`E4 (4×4)`** | **`E5 (4×4)`** | **`E6 (4×4)`** | **`E7 (4×4)`** | `E0..E3 -> p0..p3[7:0]`<br>`E4..E7 -> e_hi[31:0]` |

### 2.2 关键硬件设计要点

- **TF32 / FP16 零重叠重组**：`11×11` 拆为高 7b 与低 4b，`HH << 8` 与 `LL[7:0]` 无位重叠直接拼接；交叉项 `HL + LH` 经共享 12-bit 加法器求和，再经 18-bit 加法器合入高位。
- **INT8 复用共享 12b 加法器**：偶项（`I0/I2`）直用 `HH (8×8)`；奇项（`I1/I3`）拆成 `HL (A×B_lo4)` + `LH (B_hi4×A)`，复用同一 12-bit 加法器拼出精确 15-bit 无符号幅值乘积（最大 `128×128 = 16384 = 15'h4000`）。
- **Q 模式节能**：刻意选用最小的 `LL + LH` 跑 `4×4`，把最大的 `HH (8×8)` 与 `HL (8×4)` 隔离清 0。
- **紧凑 106-bit 输出路由**：全 Bank 仅需 **31-bit 2-to-1 MUX**，消除槽位 2..7 的死高位，相比展开成 `8×22b` 直接省下 **70 FF/Lane**。各精度无符号乘积定标如下：
  - TF32 / FP16：`U22 (I2F20)`；BF16：`U16 (I2F14)`；Q：`U8 (I2F6)`；MXFP4/NVFP4：`U8 (I6F2)`；HiF4：`U8 (I4F4)`；INT8：`U15 (I15F0)`。

---

## 3. 指数加法与 4-way 局部 MAX（`dp_exponent_bank` + `dp_max_tree`）

- **异构 4 路加法器**（[dp_exponent_bank.v](../../../../verilog/lane/dp_exponent_bank.v)）：
  - 仅配置 **2 个宽 8b→9b 加法器**（服务 `e0, e1`，兼容 TF32/FP16/BF16 与 Q 偶槽）和 **2 个窄 5b→6b 加法器**（服务 Q 奇槽 `e1/e3`），输出 30-bit 紧凑指数和 `e0[8:0], e1[8:0], e2[5:0], e3[5:0]`。
  - **E 与 INT8 全隔离**：4 个指数加法器输入全清 0；HiF4 的 `e2_a + e2_b` 独立走 2-gate 半加器（`dp_lane.v`），不进入 8-bit 宽加法器。
- **4-way 局部 MAX**（[dp_max_tree.v](../../../../verilog/arithmetic/dp_max_tree.v)）：
  - 仅比较槽位 0..3（E/INT8 下 `active=4'b0` 旁路），输出 `out_candidate[8:0]` 送至 Group 级与另一 Lane 做 2-way 比较，在**同一 S2 周期内**将公共 `in_group_max[8:0]` 返回本 Lane 寄存。

---

## 4. S1→S2 粗粒度 ICG 寄存器边界（`dp_lane.v`）

为兼顾 **N12 DC ICG 时钟门控效率**与 **RTL 可读性**，S2 寄存器按自然精度档位分为 **8 个粗粒度桶（每桶 12–38 FF，共 167 FF，无 2–6b 碎片）**：

| 寄存器桶 | 位宽 | 写使能条件（均与 `r1_en` 相与） | 存储内容 |
|---|---|---|---|
| `ff_s1_s2_valid` | 1 FF | 同步复位 `DFFRU` | `r2_valid` |
| `ff_s1_s2_ctrl` | 15 FF | 常开（全格式） | `datatype(4) + all_neg(1) + neg[3:0](4) + active[3:0](4) + special(2)` |
| `ff_s1_s2_prod_lo8` | 32 FF | 常开（全格式） | `p0..p3[7:0]`（所有格式共用的低 8-bit 乘积） |
| `ff_s1_s2_prod_mid` | 30 FF | `~r1_is_q & ~r1_is_e` | `p0..p1[15:8], p2..p3[14:8]`（Q/E 主力负载下全部关断） |
| `ff_s1_s2_prod_hi6` | 12 FF | `r1_is_tf32 \| r1_is_fp16` | `p0..p1[21:16]`（BF16/Q/E/INT8 下全部关断） |
| `ff_s1_s2_e_payload` | 38 FF | `r1_is_e` | `p_e_hi[31:0] + neg[7:4] + hif4_e2[1:0]`（仅 FP4 开启） |
| `ff_s1_s2_exp_thq` | 27 FF | `~r1_is_e & ~r1_is_int8` | 完整未拆分 9b `group_anchor, e1, e0`（E/INT8 下关断） |
| `ff_s1_s2_exp_q23` | 12 FF | `r1_is_q` | 完整未拆分 6b `e3, e2`（仅 Q 开启） |

---

## 5. 专用化 Lane 的 S2 裁剪对照（QE / Q / E）

| 维度 | Full (`dp_lane`) | QE (`dp_lane_qe`) | Q (`dp_lane_q`) | E (`dp_lane_e`) |
|---|---|---|---|---|
| **RTL 入口** | [dp_mantissa_bank.v](../../../../verilog/lane/dp_mantissa_bank.v)<br>[dp_exponent_bank.v](../../../../verilog/lane/dp_exponent_bank.v) | [dp_qe_product_bank.v](../../../../verilog/lane/dp_qe_product_bank.v) | [dp_lane_q.v](../../../../verilog/lane/dp_lane_q.v) | [dp_lane_e.v](../../../../verilog/lane/dp_lane_e.v) |
| **物理乘法器** | 2×`{8×8,8×4,4×8,4×4}` + 2×12b/18b 重组加 | **8×`4×4`**（Q 开 0..3，E 开 0..7），**0 重组加** | **4×`4×4`**，**0 重组加、0 路由 MUX** | **8×`4×4`**，**0 重组加、0 路由 MUX** |
| **指数加法与 MAX** | 2×8b + 2×5b 加；4-way 9b MAX；HiF4 半加器 | **4×5b→6b 加**；4-way **6b MAX**（E 旁路）；HiF4 半加器 | **4×5b→6b 加**；4-way **6b MAX** | **全部裁剪（0 加法器、0 MAX）** |
| **S2 额外融合** | 仅存原始乘积 | 仅存原始乘积（8×8b） | 仅存原始乘积（4×8b） | **S2 直接串联 4 路 10-bit 融合 Pair 加法器**（`±a ± b`），跳过移位级，使整条 E Lane 仅 3 级流水！ |
| **S2 寄存器桶** | 8 桶，167 FF | 5 桶（`valid/common/e_hi/q_meta/hif4_e2`），119 FF | 2 桶（`valid + payload`），**74 FF** | 2 桶（`valid + payload`），**44 FF**（4×10b Pair + 1b all_neg + 2b shift） |

### 各专用版本的裁剪要点
1. **QE (`dp_lane_qe`)**：卸下全部 `8×8/8×4` 大乘法器与重组加法器，换为纯 `8×(4×4)`；指数加法缩为 4 个 `U5+U5=U6`，MAX 树位宽从 10b 缩为 7b；S2 寄存器精简为 4 个粗粒度数据桶。
2. **Q (`dp_lane_q`)**：进一步砍半乘法器为 `4×(4×4)`，彻底去除 E 槽与 HiF4 `e2` 逻辑，S2 全部载荷合并为 1 个 73-bit DFFE。
3. **E (`dp_lane_e`)**：彻底删除指数加法、MAX 树、特殊值与 `active`；并且**把 `8→4` 融合 Pair 加法器前移并入 S2**（4×4 乘法 + 10b 加法在一拍内极轻松），直接寄存 4 个 10-bit 带符号 Pair（44 FF），为后续 S3 提前完成 Lane 规约创造条件。
