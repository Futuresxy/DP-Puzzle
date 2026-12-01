> 功能：定义 E8 专用 lane v2.0 融合 pair 加法、4:2 CSA 树与 S3 常量拼接 e2 融合；范围：E-only 及混合 DP 的 E 扩展前端；版本：v2.0；修改时间：2026-12-02 02:26:00 +0800；对应代码：[dp_lane_e.v](../../../verilog/lane/dp_lane_e.v)、[dp_lane_e_shift.v](../../../verilog/lane/dp_lane_e_shift.v)、[dp_lane_unpack_e.v](../../../verilog/unpack/dp_lane_unpack_e.v)、[dp_decode_e_nibble.v](../../../verilog/unpack/dp_decode_e_nibble.v)。

# E8 专用 lane（v2.0）

`v1.9 → v2.0`：~~`ARCHITECTURE_V19` 兼容分支、S2 8×9b 独立补码取反器 + 4×10b `dp_sum_tree`、S3 3-CPA `dp_sum_tree(N=4)` 与可变左移 `<<<`~~ → 移除 `ARCHITECTURE_V19` 历史开关；S1 采用统一组合积木 `dp_decode_e_nibble` + 预配对符号/移位打包 `dp_lib_DFFE`；S2 改用 **4 路单 10-bit 融合 `±a ± b` 加法器**（消除全部 8 个 9b 补码器）；S3 改用 **扁平 `dp_csa_4to2` + 唯一 12-bit CPA** 及显式 **3 路常量拼接左移 MUX**，直接输出 S14 融合和。

## 1. 能力与统一 S1 解包

- 每 lane 每拍处理 8 项 FP4（支持 MXFP4 / NVFP4 / HiF4），静态裁除 T / H / Q / INT8 及所有元素指数/分类通路。
- [dp_lane_unpack_e.v](../../../verilog/unpack/dp_lane_unpack_e.v) 复用纯组合积木 [dp_decode_e_nibble.v](../../../verilog/unpack/dp_decode_e_nibble.v) 完成 E2M1 LUT 与 HiF4 `e1` 移位；S1 前完成 8 路 `a_sign ^ b_sign` 预配对与 2-bit `shift`（MX/NV 固定 `2'd2`，HiF4 为 `e2_a + e2_b`），仅 2 组同使能 `dp_lib_DFFE`（74 FF/lane）。

## 2. S1–S3 流水与定点布局

S/U 后数字为总位宽；S/I/F 中 I 不含符号位。

| 阶段 | v2.0 计算电路 | 寄存输出主体 |
| --- | --- | --- |
| **S1** | `dp_lane_unpack_e`（共用 `dp_decode_e_nibble` + 预配对符号与 2b shift） | 两侧 8×U4 幅值、8b `product_negative`、2b `shift` |
| **S2** | 8× unsigned 4×4 乘法 + **4× 单 10b 融合 `±a ± b` 加法器**（`inv_a + inv_b + {neg_a & neg_b, neg_a ^ neg_b}`） | 打包 `dp_lib_DFFE`：`4×S10 pair`、`all_negative`、`2b shift` |
| **S3** | **扁平 `dp_csa_4to2`（12b）+ 唯一 12b CPA** + `dp_lane_e_shift` 3 路常量拼接左移（0/1/2 位） | 打包 `dp_lib_DFFE`：**S14 融合和 `out_sop`**、`out_all_negative` |

| 信号 / 精度 | S | I | F |
| --- | ---: | ---: | ---: |
| MXFP4 / NVFP4 乘积幅值 | 0 | 6 | 2 |
| HiF4 乘积幅值 | 0 | 4 | 4 |
| MXFP4 / NVFP4 pair | 1 | 7 | 2 |
| HiF4 pair | 1 | 5 | 4 |
| S3 融合后统一 `out_sop`（S14） | 1 | 9 | 4 |

HiF4 lane 绝对值上限 `8 × 14² × 4 = 6272`，MX/NV 上限 `8 × 12² × 4 = 4608`，S14 完全无截断、无中间舍入。S4 组求和与 abs 由 [E16 group](../group/dp_group_E.md) 持有。

## 3. 验证状态

- Verilator 5.050 `-Wall` lint：0 error / 0 warning（含 `dp_group_e`、`dp_top_e`、`dp_top_e64`）。
- 70,000 周期混合随机/边界等价仿真：经由 `dp_group_e` 对照 `dp_group` v2.0，27,479 笔 E 请求 **100% bit-exact（0 mismatch）**。
