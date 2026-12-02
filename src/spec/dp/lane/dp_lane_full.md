> 功能：定义全精度多格式 Lane（T1/H2/Q4/E8/INT8）的 S1–S4 微架构设计；范围：统一解包、分精度乘法、异构局部对齐与 S4 扁平求和树；版本：v2.0.1；修改时间：2026-12-02 22:41:56 +08:00；对应代码：[dp_lane.v](../../../verilog/lane/dp_lane.v)、[dp_lane_unpack.v](../../../verilog/unpack/dp_lane_unpack.v)、[dp_decode_th_int.v](../../../verilog/unpack/dp_decode_th_int.v)、[dp_decode_q_byte.v](../../../verilog/unpack/dp_decode_q_byte.v)、[dp_decode_e_nibble.v](../../../verilog/unpack/dp_decode_e_nibble.v)、[dp_mantissa_bank.v](../../../verilog/lane/dp_mantissa_bank.v)、[dp_mul_unit.v](../../../verilog/lane/dp_mul_unit.v)、[dp_exponent_bank.v](../../../verilog/lane/dp_exponent_bank.v)、[dp_lane_align.v](../../../verilog/lane/dp_lane_align.v)。

# 全精度 Lane：`dp_lane`（T1 / H2 / Q4 / E8 / INT8）

`dp_lane` 是 Base Group 的核心执行单元，在 4 级流水（S1–S4）内兼容全部 11 种精度格式。

## 1. S1–S4 微架构流水划分

| 流水级 | 核心计算逻辑 | 关键寄存器与门控 | RTL 入口 |
|---|---|---|---|
| **S1 解包（Unpack）** | 2 层统一解包：底层 3 个专用解码器并行解码 T/H/INT8、Q 字节、E 半字节，经紧凑格式路由输出规范尾数、无偏/偏移指数、乘积符号、特殊值与 `e2` 移位量 | 按格式族分组门控寄存器（T/H/Q 指数与尾数、E 尾数/符号/e2、INT8 标志）并寄存已译码的算术使能 | [dp_lane_unpack.v](../../../verilog/unpack/dp_lane_unpack.v) |
| **S2 乘法与组内 `MAX`** | 尾数乘法阵列生成乘积幅值；并行完成 4 路指数相加，通过 `out_candidates` 和活动掩码参与组级 8 路并行比较 | 8 组粗粒度精度门控寄存器桶（每组 12–38 FF，共 167 FF：`lo8`/`mid`/`hi6`/`e_payload`/`exp_thq`/`exp_q23`/`ctrl`/`valid`），无 2–6b 碎片拆分 | [dp_mantissa_bank.v](../../../verilog/lane/dp_mantissa_bank.v)、[dp_exponent_bank.v](../../../verilog/lane/dp_exponent_bank.v) |
| **S3 局部对齐与旁路** | T/H/Q 走 4 路特化 `dp_rtz_shift` 对齐至 `LOCAL_W=27`；E 走 4 路融合 Pair 加法器 `(+/-a +/- b)` 直接旁路移位器；INT8 走 16-bit 补码直通旁路；共享 1 级 XOR 反码 + `cin_sum` | 4 × 28-bit 叶子采用 2 段粗粒度门控（高 12b / 低 16b，E 模式下关闭低 16b，与 `dp_lane_qe` 一致）+ 合并控制桶（12 FF） | [dp_lane_align.v](../../../verilog/lane/dp_lane_align.v) |
| **S4 Lane 求和树** | 扁平 `4:2 CSA + 3:2 CSA + 唯一 30-bit CPA` 同时规约 4 叶子 + `cin_sum`；HiF4 在树后以 3-way 常量拼接消耗 `e2`；统一 2-bit 坐标左移输出 `S4 SOP (30b)` | 2 段粗粒度输出寄存（高 14b + 控制共 18 FF / 低 16b 仅非 E 使能，与 `dp_lane_qe` 一致） | [dp_lane.v](../../../verilog/lane/dp_lane.v) |

## 2. 核心设计亮点与电路取舍

### 2.1 两层统一解包（Two-Tier Unified Unpack）
- 底层拆分为三个纯组合解码原语：[dp_decode_th_int.v](../../../verilog/unpack/dp_decode_th_int.v)（TF32/FP16/BF16/INT8）、[dp_decode_q_byte.v](../../../verilog/unpack/dp_decode_q_byte.v)（MXFP8/MXFP6）、[dp_decode_e_nibble.v](../../../verilog/unpack/dp_decode_e_nibble.v)（MXFP4/NVFP4/HiF4）。
- **设计理由**：Base / QE / Q / E 四类 Lane 均直接复用这 3 个底层解码器，保证格式语义（尤其是次正规数、HiF4 `e1` 预移位、特殊值编码）在全仓**单一来源、零分叉**；同时上层在 S1 入口做符号异或（`sign_a ^ sign_b`）与乘积级特殊值预配对，压缩跨级寄存器位宽（特殊值判定、钳位与归约细节见 [special.md](special.md)）。

### 2.2 并行尾数乘法

每 Lane 的两组 [dp_mul_unit.v](../../../verilog/lane/dp_mul_unit.v) 各含一套 11×11 宽乘法、一套 INT8 奇项 8×8 乘法和四路 4×4 乘法。宽乘法在 BF16 与 INT8 偶项使用低 8 位，两种宽度的部分积均经 CSA 压缩后用分组超前进位求值。Q 和 E 共用窄乘法器。S1 将精度译码结果与尾数同时锁存，S2 直接使用这些使能隔离操作数。完整槽位映射见 [乘法阵列](mul.md)。

### 2.3 异构输入位宽局部移位器与 E/INT8 旁路（Specialized Local Shifters & Bypass）
- 在 [dp_lane_align.v](../../../verilog/lane/dp_lane_align.v) 中，4 路移位器并非全部做成 22-bit 宽输入，而是按物理槽位承载的最大格式精准特化：
  - **Slot 0（`THQ` 槽）**：唯一承载 TF32/FP16/BF16/Q，输入宽度 `IN_W = 22`；
  - **Slot 1（`HQ` 槽）**：承载 FP16/BF16/Q，输入宽度 `IN_W = 22`（无 TF32 逻辑）；
  - **Slot 2、3（`Q` 槽）**：仅承载 Q 格式，输入宽度压缩至 **`IN_W = 8`**，大幅削减移位器 MUX 面积。
- **E 类与 INT8 旁路**：FP4（8 项两两融合为 4 个 10-bit Pair）与 INT8（4 个 16-bit 乘积）完全不经过上述 4 路移位器，直接高对齐注入 S3 叶子高位，低位寄存器时钟门控关闭。

### 2.4 S3 延迟反码与 S4 扁平 CSA 规约
- S3 取消 4 路独立的 28-bit 补码加法器，负数仅经 1 级 XOR 取反，并将负号个数汇总为 3-bit `cin_sum` 传入 S4。
- S4 用一层 `4:2 CSA + 3:2 CSA` 将 4 个 28-bit 叶子与 `cin_sum` 压缩为两路，再由**唯一 30-bit CPA** 采用分组超前进位完成求值。S3 的 E 成对求和也先做 CSA 压缩，再做一次进位传播。
