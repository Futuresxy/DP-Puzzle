> 功能：定义 QE 混合专用 Group（Q8 / E16）的 S1–S5 微架构设计；范围：2-bit 紧凑模式、门控 Scale 乘法与统一 S5 出口；版本：v2.0；修改时间：2026-12-02 10:10:00 +08:00；对应代码：[dp_group_qe.v](../../../verilog/group/dp_group_qe.v)、[dp_lane_qe.v](../../../verilog/lane/dp_lane_qe.v)、[dp_scale_unpack.v](../../../verilog/unpack/dp_scale_unpack.v)、[dp_scale_multiply.v](../../../verilog/arithmetic/dp_scale_multiply.v)。

# QE 混合专用 Group：`dp_group_qe`（Q8 / E16）

`dp_group_qe` 封装 2 个 [dp_lane_qe.v](../../../verilog/lane/dp_lane_qe.v)，面向独立 `Q32E64` 及混合扩展 `T8H16Q64E128 / Q96E192 / Q128E256`，对外严格满足统一 S5 6-端口契约。

## 1. 相比 `dp_group` 的核心裁剪与优化

1. **2-bit 紧凑模式编码（Compact 2-bit Group Mode）**：
   - Group 入口将 4-bit `in_datatype` 折叠为 2-bit `{MODE_Q, MODE_MXFP4, MODE_SCALED_E}` 随 S1–S5 流水传递，替代 4-bit 格式寄存与重复比较器。
2. **仅 6-bit 跨 Lane Q 指数 `MAX`**：
   - S2 仅对 Q 模式执行 2-way 6-bit `MAX`；E 模式完全关闭该比较树。
3. **NVFP4/HiF4 门控 Scale 乘法与 3-way 坐标偏移**：
   - S2 的 `4×4` 系数乘法与 S5 的 `14×8` Scale 乘法仅在 `MODE_SCALED_E` 时使能，Q 与 MXFP4 模式下操作数隔离并关闭系数寄存器；
   - S3 容器坐标偏移表从 6 项缩减为 3 项（`Q_MSB_OFFSET = -26`、`MX_MSB_OFFSET = +9`、`SCALED_MSB_OFFSET = +11`）。
4. **3 段精度门控输出**：
   - S5 输出幅值按 `[29:16]`（14b）、`[15:8]`（8b）、`[7:0]`（8b）分段门控，与 `dp_group` 保持 100% 逐比特一致。
