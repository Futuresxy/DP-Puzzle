> 功能：定义纯 E 专用 Lane（E8：MXFP4/NVFP4/HiF4）的 S1–S3 极简微架构设计；范围：无指数 MAX、无宽移位器的 3 级窄通路；版本：v2.0；修改时间：2026-12-02 10:08:00 +08:00；对应代码：[dp_lane_e.v](../../../verilog/lane/dp_lane_e.v)、[dp_lane_unpack_e.v](../../../verilog/unpack/dp_lane_unpack_e.v)、[dp_decode_e_nibble.v](../../../verilog/unpack/dp_decode_e_nibble.v)、[dp_lane_e_shift.v](../../../verilog/lane/dp_lane_e_shift.v)。

# E 专用 Lane：`dp_lane_e`（E8：MXFP4 / NVFP4 / HiF4）

`dp_lane_e` 用于独立 `E64` 及所有 E 专用扩展配置（如 `T8H16Q32E96 / E128 / E192 / E256`）。利用 FP4 极窄的动态范围特性，**完全消除指数 `MAX` 树与桶形移位器**，仅用 **3 级流水（S1–S3）**即完成 8 元素点积与 HiF4 `e2` 融合。

## 1. S1–S3 极简窄通路设计

| 流水级 | 核心计算逻辑 | 数据格式与位宽 |
|---|---|---|
| **S1 解包** | [dp_lane_unpack_e.v](../../../verilog/unpack/dp_lane_unpack_e.v) 复用 `dp_decode_e_nibble` 解码 8 对 4-bit Nibble（HiF4 已吸收 `e1`），同时预计算 8 路乘积符号与 2-bit `r1_shift`（MXFP4/NVFP4 固定 0；HiF4 为 `e2_a + e2_b ∈ {0, 1, 2}`） | `8 × 4b` 尾数、`8b` 符号、`2b` 移位 |
| **S2 乘法 + Pair 融合** | 8 个 `4×4 -> 8b` 无符号乘法器，随后直接串联 4 个单加法器融合 Pair 单元 `(+/-a +/- b)`，在同拍内完成符号恢复与两两合并 | 乘积 `U8` → 4 × `10-bit` 有符号 Pair（`S1I7F2` / `S1I5F4`） |
| **S3 扁平树 + `e2` 融合** | 1 个 12-bit `4:2 CSA` + 唯一 12-bit CPA 求出 4 Pair 和；随即经 [dp_lane_e_shift.v](../../../verilog/lane/dp_lane_e_shift.v) 做 3-way 常量拼接（左移 0/1/2 位）完成 `e2` 坐标统一 | 统一输出 **`14-bit` 有符号 `out_sop`（`S1I9F4`）** |

## 2. 为什么能做到极低面积与功耗？

1. **零指数 `MAX` 与零移位器**：MXFP4 / NVFP4（E2M1，数值范围 `0..6`）与 HiF4（S1P2 + `e1`）的所有乘积幅值都能在 8-bit 精确无损定点表示，不需要任何指数比较或对齐移位。
2. **数据位宽缩减超 50%**：全路径宽度始终保持在 `8b → 10b → 12b → 14b`（相比全精度 Lane 的 `28b → 30b` 缩小一半以上），寄存器与组合翻转大幅下降。
3. **S3 提前出结果，留足 Group S4/S5 余量**：`dp_lane_e` 在 S3 结束，对应 [dp_group_e.md](../group/dp_group_e.md) 在 S4 完成两 Lane 相加与取绝对值、S5 完成 `14×8` Scale 乘法与窄 `U22` LZD，与全精度 Group 精确保持 **S5 同拍对齐**。
