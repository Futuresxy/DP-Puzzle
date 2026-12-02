> 功能：定义 QE 混合专用 Lane（Q4 / E8）的 S1–S4 微架构设计；范围：Q/E 共享 4×4 乘法阵列、窄移位对齐与 E 旁路融合；版本：v2.0；修改时间：2026-12-02 10:08:00 +08:00；对应代码：[dp_lane_qe.v](../../../verilog/lane/dp_lane_qe.v)、[dp_qe_product_bank.v](../../../verilog/lane/dp_qe_product_bank.v)、[dp_decode_q_byte.v](../../../verilog/unpack/dp_decode_q_byte.v)、[dp_decode_e_nibble.v](../../../verilog/unpack/dp_decode_e_nibble.v)。

# QE 混合专用 Lane：`dp_lane_qe`（Q4 / E8）

`dp_lane_qe` 用于同时扩展 FP8/FP6（Q）与 FP4（E）算力配比（如 `Q32E64`、`T8H16Q64E128`、`T8H16Q128E256`），与全精度 `dp_lane` 保持完全同步的 4 级流水（S1–S4）。

## 1. 相比全精度 `dp_lane` 的核心裁剪

| 模块 | 全精度 `dp_lane` | QE 专用 `dp_lane_qe` | 面积与功耗收益 |
|---|---|---|---|
| **S1 解包** | T/H/INT8 + Q + E 三路解码 | 仅保留 `dp_decode_q_byte` + `dp_decode_e_nibble` | 去除全部 TF32/FP16/BF16/INT8 解码与分类逻辑 |
| **S2 乘法器** | 2 × `11×11` 可分裂乘法单元 | **8 × `4×4` 无符号乘法**（[dp_qe_product_bank.v](../../../verilog/lane/dp_qe_product_bank.v)） | Q 激活前 4 路、E 激活全部 8 路，完全移除 `8×8` / `11×11` 宽阵列 |
| **S2 指数通路** | 9-bit 指数相加与 4-way `MAX` | **6-bit Q 指数相加与 4-way `MAX`**（E 模式下门控） | 指数位宽缩减 33%，仅覆盖 Q 范围 |
| **S3 移位器** | 2 路 `IN_W=22` + 2 路 `IN_W=8` | **全部 4 路 `IN_W=8` 窄右移**（`dp_rtz_shift`） | 砍掉两个 22-bit 宽桶形移位器 |

## 2. S1–S4 核心数据流

1. **S1**：统一 QE 解包；Q 模式输出 4 组 4-bit 尾数、5-bit 指数与特殊值；E 模式输出 8 组 4-bit 尾数（HiF4 已在解码器吸收 `e1`）与 2-bit `e2` 移位量。
2. **S2**：[dp_qe_product_bank.v](../../../verilog/lane/dp_qe_product_bank.v) 并行计算 8 个 8-bit 乘积（Q 模式仅使能低 4 路，高 4 路操作数隔离）；并行计算 Q 的 4 路 6-bit 乘积指数与组内 `MAX` 候选，以及 HiF4 的 2-gate `e2` 控制。
3. **S3**：
   - **Q 模式**：4 个 8-bit 乘积经 `IN_W=8` 窄右移对齐至 `LOCAL_W=27`，负数经 1 级 XOR 反码并统计 3-bit `cin_sum`；
   - **E 模式**：8 个 8-bit 乘积旁路移位器，经 4 个单级融合加法器 `(+/-a +/- b)` 合并为 4 个 10-bit 有符号 Pair，高对齐填充至叶子高 12-bit，低 16-bit 寄存器门控关闭。
4. **S4**：Q 与 E 共享同一扁平 `4:2 + 3:2 CSA` 与唯一 `30-bit CPA`；E 模式在 CPA 后通过 3-way 常量拼接消耗 `e2`（输出高 14-bit 有效 `S1I9F4`），并输出与 `dp_lane` 同宽的 `30-bit out_sop`。
