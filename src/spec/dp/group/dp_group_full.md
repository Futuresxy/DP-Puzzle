> 功能：定义全精度 Group（T2/H4/Q8/E16/INT8）的 S1–S5 微架构设计；范围：2-Lane 协同、无偏 Scale 融合、S3 容器坐标预计算与 S5 LZD/门控；版本：v2.0；修改时间：2026-12-02 10:10:00 +08:00；对应代码：[dp_group.v](../../../verilog/group/dp_group.v)、[dp_scale_unpack.v](../../../verilog/unpack/dp_scale_unpack.v)、[dp_scale_multiply.v](../../../verilog/arithmetic/dp_scale_multiply.v)、[dp_lzd.v](../../../verilog/arithmetic/dp_lzd.v)。

# 全精度 Group：`dp_group`（T2 / H4 / Q8 / E16 / INT8）

`dp_group` 封装 2 个全精度 `dp_lane`，在 5 级流水（S1–S5）内完成组内点积、Block Scale 融合与坐标归一化准备。

## 1. S1–S5 关键协同路径

1. **S1 Scale 解包（[dp_scale_unpack.v](../../../verilog/unpack/dp_scale_unpack.v)）**：
   - 将 `in_scale_a / in_scale_b` 统一解码为**无偏有符号指数** `exp_a / exp_b`、4-bit 无符号尾数 `mant_a / mant_b`（UE8M0 时旁路）、零标志与 NaN 标志。
   - **Scale 系数预乘**：对 NVFP4 (E4M3) 与 HiF4 (E6M2) 在 S2 计算 `4×4 -> 8-bit` 无符号 Scale 系数乘积 `scale_coeff = mant_a * mant_b`（其余模式门控关闭）。
2. **S2 跨 Lane 公共指数 `MAX`**：
   - 收集两个 `dp_lane` 的 `out_candidate`，经 2-way `dp_max_tree` 选出组内公共最大乘积指数 `group_prod_exp_max` 并广播回两 Lane。
3. **S3 10-bit 容器 MSB 指数预计算（Container MSB Exponent Precomputation）**：
   - 在 S3 提前完成：
     $$\text{out\_anchor} = E_{\text{group\_max}} + E_{\text{scale\_a}} + E_{\text{scale\_b}} + \text{COORD\_OFFSET}_{\text{fmt}}$$
   - **设计理由**：`COORD_OFFSET` 为 6 个与 `LOCAL_W` 无关的格式常量（见 [stage-bitwidths.md](../common/stage-bitwidths.md)）；将 3 输入加法提前到 S3 完成，彻底移出 S5 关键路径，S4/S5 仅需寄存透传 10-bit `anchor`。
4. **S5 两 Lane 规约、Scale 乘法与无加法器 LZD**：
   - 两路 30-bit `lane_sop` 相加（31-bit）并取原码（符号 `out_negative` + 30-bit 无符号幅值）；
   - **共享 14×8 无符号 Scale 乘法（[dp_scale_multiply.v](../../../verilog/arithmetic/dp_scale_multiply.v)）**：仅对 NVFP4 / HiF4 激活，将高 14-bit 紧凑幅值乘以 8-bit `scale_coeff`，得到 22-bit 精确幅值并高对齐输出；其余模式直接旁路；
   - **前导零计数与 `compare_exp`**：[dp_lzd.v](../../../verilog/arithmetic/dp_lzd.v) 采用纯二分查找树（Adder-Free Binary Tree）直接输出前导零计数 `z`，随即在 S5 完成一次 10-bit 减法 `out_compare_exp = out_anchor - z`（INT8 与特殊值/零时不计 LZD）；
   - **3 段精度门控输出寄存器**：`out_magnitude[29:16]`、`[15:8]`、`[7:0]` 分别按有效位宽门控使能（MXFP4 仅使能高 14b，NVFP4/HiF4 仅使能高 22b）。

## 2. 设计亮点总结

- **消除 S5 冗余减法器与 `out_z` 端口**：Group 在 S5 一次性输出 `out_anchor`（容器 MSB）与 `out_compare_exp`（真实 MSB），不再向 S6 传递 `z` 并在 S6 重复做减法。
- **LZD 仅计数、不移位**：S5 不放置 30-bit 桶形移位器，消除前导零的左移与全局对齐的右移在 S6 合并为**单次双向移位**，整机少一级宽桶形移位器。
- **INT8 零污染旁路**：INT8 下 18-bit 组和直接进入高 18 位（低 12 位门控），跳过 Scale 乘法与 LZD。
