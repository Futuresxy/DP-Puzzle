> 功能：定义纯 E 专用 Group（E16：MXFP4/NVFP4/HiF4）的 S1–S5 极窄微架构设计；范围：S4 提前 sum/abs、S5 14×8 Scale 乘法与窄 U22 LZD；版本：v2.0；修改时间：2026-12-02 10:10:00 +08:00；对应代码：[dp_group_e.v](../../../verilog/group/dp_group_e.v)、[dp_lane_e.v](../../../verilog/lane/dp_lane_e.v)、[dp_scale_unpack.v](../../../verilog/unpack/dp_scale_unpack.v)、[dp_scale_multiply.v](../../../verilog/arithmetic/dp_scale_multiply.v)、[dp_lzd.v](../../../verilog/arithmetic/dp_lzd.v)。

# E 专用 Group：`dp_group_e`（E16：MXFP4 / NVFP4 / HiF4）

`dp_group_e` 封装 2 个 3 级流水的 [dp_lane_e.v](../../../verilog/lane/dp_lane_e.v)，面向独立 `E64 (0,0,0,4)` 及所有 E 专用扩展配置（`T8H16Q32E96 / E128 / E192 / E256`）。它是四类 Group 中面积最小、能效最高的计算积木。

## 1. S1–S5 流水重排与极窄通路设计

得益于 `dp_lane_e` 在 S3 提前输出 `14-bit` 有符号 `lane_sop`（已完成 `e2` 融合），`dp_group_e` 将原本集中在 S5 的任务均衡拆分到 S4 与 S5：

| 流水级 | 核心操作 | 位宽与门控特征 |
|---|---|---|
| **S1–S3** | 2 × `dp_lane_e` 完成 E8 点积与 `e2` 融合；并行单比特模式（`is_scaled_e`）控制 `dp_scale_unpack`、S2 `4×4` 系数乘法与 S3 10-bit `out_anchor` 计算 | 仅 2 项坐标偏移（`MX = +9`、`SCALED_E = +11`），无跨 Lane `MAX` |
| **S4 组和与原码** | 两路 `14-bit` `lane_sop` 相加（15-bit）并提前取绝对值与符号，寄存 **14-bit 无符号幅值** | 相比全精度 Group（S4 寄存 2 × 30b = 60 FF），S4 仅需 **14 FF** |
| **S5 Scale 乘法 + 窄 `U22` LZD** | NVFP4/HiF4 激活 `14×8 -> 22b` 乘法器（MXFP4 旁路左对齐）；采用**窄 `U22` `dp_lzd`** 计数并生成 `out_compare_exp` | 输出仅寄存高 **22 个触发器**，低 `MAG_W - 22 = 8` 位直接**硬连线接 `0`** |

## 2. 相比 `dp_group` 的核心收益

- **触发器大幅削减**：S4 消除 60-bit 双 Lane 宽寄存，S5 输出消除低 8 个无意义触发器（仅 22 FF）；
- **组合逻辑最轻**：无指数 `MAX`、无桶形移位器、LZD 从 30-bit 缩小到 22-bit、S4/S5 级间时序裕量充裕；
- **100% 兼容统一后端**：低 8 位硬接 `0` 后补足 `MAG_W = 30`，S5 6-端口与全精度 `dp_group` 无缝对接。
