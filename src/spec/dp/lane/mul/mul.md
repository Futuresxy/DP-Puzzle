> 功能：定义 Lane S2 级乘法、指数候选与精度门控寄存器边界；范围：Full 全精度 S2 架构及 QE/Q/E 三类专用化裁剪对照；版本：v2.0.1；修改时间：2026-12-02 22:41:56 +08:00；对应代码：[dp_lane.v](../../../../verilog/lane/dp_lane.v)、[dp_mantissa_bank.v](../../../../verilog/lane/dp_mantissa_bank.v)、[dp_mul_unit.v](../../../../verilog/lane/dp_mul_unit.v)、[dp_exponent_bank.v](../../../../verilog/lane/dp_exponent_bank.v)、[dp_max_tree.v](../../../../verilog/arithmetic/dp_max_tree.v)、[dp_qe_product_bank.v](../../../../verilog/lane/dp_qe_product_bank.v)、[dp_lane_qe.v](../../../../verilog/lane/dp_lane_qe.v)、[dp_lane_q.v](../../../../verilog/lane/dp_lane_q.v)、[dp_lane_e.v](../../../../verilog/lane/dp_lane_e.v)。

# S2 指数候选与流水寄存器

全精度 Lane 的尾数路径按 [乘法阵列与槽位映射](../mul.md) 计算。S1 同拍寄存数据和译码后使能，S2 生成乘积幅值与 T/H/Q 指数候选。两个 Lane 各输出四组候选及活动位，Group 在同一 S2 拍并行比较八组候选，选出公共最大指数。E 和 INT8 候选均屏蔽。HiF4 共享 `e2` 走独立半加器。

两条宽指数加法器支持 H 的 8 位输入及 Q 的低 5 位输入，另两条 5 位输入加法器计算 Q 奇项。QE 和 Q 专用 Lane 保留各自的 4 路局部 MAX 和组级 MAX。

## 1. S1→S2 粗粒度 ICG 寄存器边界（`dp_lane.v`）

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

## 2. 专用化 Lane 的 S2 裁剪对照（QE / Q / E）

| 维度 | Full (`dp_lane`) | QE (`dp_lane_qe`) | Q (`dp_lane_q`) | E (`dp_lane_e`) |
|---|---|---|---|---|
| **RTL 入口** | [dp_mantissa_bank.v](../../../../verilog/lane/dp_mantissa_bank.v)<br>[dp_exponent_bank.v](../../../../verilog/lane/dp_exponent_bank.v) | [dp_qe_product_bank.v](../../../../verilog/lane/dp_qe_product_bank.v) | [dp_lane_q.v](../../../../verilog/lane/dp_lane_q.v) | [dp_lane_e.v](../../../../verilog/lane/dp_lane_e.v) |
| **物理乘法器** | 2×`{11×11, 8×8, 4×4 × 4}` | **8×`4×4`**（Q 开 0..3，E 开 0..7），**0 重组加** | **4×`4×4`**，**0 重组加、0 路由 MUX** | **8×`4×4`**，**0 重组加、0 路由 MUX** |
| **指数加法与 MAX** | 2×8b + 2×5b 加；组级 8-way 9b MAX；HiF4 半加器 | **4×5b→6b 加**；4-way **6b MAX**（E 旁路）；HiF4 半加器 | **4×5b→6b 加**；4-way **6b MAX** | **全部裁剪（0 加法器、0 MAX）** |
| **S2 额外融合** | 仅存原始乘积 | 仅存原始乘积（8×8b） | 仅存原始乘积（4×8b） | **S2 直接串联 4 路 10-bit 融合 Pair 加法器**（`±a ± b`），跳过移位级，使整条 E Lane 仅 3 级流水！ |
| **S2 寄存器桶** | 8 桶，167 FF | 5 桶（`valid/common/e_hi/q_meta/hif4_e2`），119 FF | 2 桶（`valid + payload`），**74 FF** | 2 桶（`valid + payload`），**44 FF**（4×10b Pair + 1b all_neg + 2b shift） |

### 各专用版本的裁剪要点
1. **QE (`dp_lane_qe`)**：仅实例化 `8×(4×4)`；指数加法缩为 4 个 `U5+U5=U6`，MAX 树位宽从 10b 缩为 7b；S2 寄存器精简为 4 个粗粒度数据桶。
2. **Q (`dp_lane_q`)**：进一步砍半乘法器为 `4×(4×4)`，彻底去除 E 槽与 HiF4 `e2` 逻辑，S2 全部载荷合并为 1 个 73-bit DFFE。
3. **E (`dp_lane_e`)**：彻底删除指数加法、MAX 树、特殊值与 `active`；并且**把 `8→4` 融合 Pair 加法器前移并入 S2**（4×4 乘法 + 10b 加法在一拍内极轻松），直接寄存 4 个 10-bit 带符号 Pair（44 FF），为后续 S3 提前完成 Lane 规约创造条件。
