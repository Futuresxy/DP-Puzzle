> 功能：定义全精度 Group（T2/H4/Q8/E16/INT8）的 S1–S5 微架构设计；范围：2-Lane 协同、无偏 Scale 融合、S3 容器坐标预计算、各精度 Anchor/LZD 推导与 S5 门控；版本：v2.0.1；修改时间：2026-12-02 22:41:56 +08:00；对应代码：[dp_group.v](../../../verilog/group/dp_group.v)、[dp_scale_unpack.v](../../../verilog/unpack/dp_scale_unpack.v)、[dp_scale_multiply.v](../../../verilog/arithmetic/dp_scale_multiply.v)、[dp_lzd.v](../../../verilog/arithmetic/dp_lzd.v)。

# 全精度 Group：`dp_group`（T2 / H4 / Q8 / E16 / INT8）

`dp_group` 封装 2 个全精度 `dp_lane`，在 5 级流水（S1–S5）内完成组内点积、Block Scale 融合与坐标归一化准备。

## 1. S1–S5 关键协同路径

1. **S1 Scale 解包（[dp_scale_unpack.v](../../../verilog/unpack/dp_scale_unpack.v)）**：
   - 将 `in_scale_a / in_scale_b` 统一解码为**无偏有符号指数** `exp_a / exp_b`、4-bit 无符号尾数 `mant_a / mant_b`（UE8M0 时旁路）、零标志与 NaN 标志。
   - **Scale 系数预乘**：对 NVFP4 (E4M3) 与 HiF4 (E6M2) 在 S2 计算 `4×4 -> 8-bit` 无符号 Scale 系数乘积 `scale_coeff = mant_a * mant_b`（其余模式门控关闭）。
2. **S2 跨 Lane 公共指数 `MAX`**：
   - 收集两个 `dp_lane` 的四路 `out_candidates` 和活动掩码。组内并行比较八组候选，单热选出 `group_prod_exp_max`，供两 Lane 在 S3 局部对齐。
3. **S3 10-bit 容器 MSB 指数预计算（Container MSB Exponent Precomputation）**：
   - 在 S3 提前完成 `out_anchor`（即 `A_raw`）的 3 输入加法，彻底移出 S5 关键路径，S4/S5 仅需寄存透传 10-bit `anchor`（完整公式与分精度推导见第 2 节）。
4. **S5 两 Lane 规约、Scale 乘法与无加法器 LZD**：
   - 两路 30 位 `lane_sop` 以分组超前进位求 31 位和，幅值的取反进位由并行低位归约得到。
   - **共享 14×8 无符号 Scale 乘法（[dp_scale_multiply.v](../../../verilog/arithmetic/dp_scale_multiply.v)）**：仅对 NVFP4 / HiF4 激活，E 的结构零低位允许单独计算窄组和，将 14 位幅值乘以 8 位 `scale_coeff`。22 位精确乘积左对齐到组输出。缩放与未缩放幅值各自计算 LZD，再选择结果。
   - **前导零计数与 `compare_exp`**：[dp_lzd.v](../../../verilog/arithmetic/dp_lzd.v) 采用纯二分查找树（Adder-Free Binary Tree）直接输出前导零计数 `z`，随即在 S5 完成一次 10-bit 减法 `out_compare_exp = out_anchor - z`（INT8 与特殊值/零时不计 LZD）；
   - **3 段精度门控输出寄存器**：`out_magnitude[29:16]`、`[15:8]`、`[7:0]` 分别按有效位宽门控使能（MXFP4 仅使能高 14b，NVFP4/HiF4 仅使能高 22b）。

## 2. Anchor 重计算与 LZD 归一化指数推导

### 2.1 容器 MSB 指数 `out_anchor`（`A_raw`）的统一推导

S5 输出的无符号幅值容器 `out_magnitude[MAG_W-1:0]`（`MAG_W = LOCAL_W + 3 = P + 5`，默认 `LOCAL_W = 27 -> P = 25, MAG_W = 30`）在不同精度下具有固定的定点格式 **`S = 0, I = I_group, F = F_group`**（满足 `I_group + F_group = MAG_W`）：

- 容器最高位 `out_magnitude[MAG_W - 1]` 相对小数点的定点权重为：
  $$2^{(MAG\_W - 1) - F_{\text{group}}} = 2^{I_{\text{group}} - 1}$$
  可见 `I_group - 1` **完全与 `LOCAL_W`（`P`）无关**。
- 叠加组内公共乘积指数 `E_group_max`（含 `2 × bias_elem` 偏移）与两个**已去偏置**的块缩放指数 `E_scale_a + E_scale_b`，容器最高位 `out_magnitude[MAG_W - 1]` 对应的真实数学指数即 **`out_anchor`**：
  $$\text{out\_anchor} = E_{\text{group\_max}} + E_{\text{scale\_a}} + E_{\text{scale\_b}} + \underbrace{\left(I_{\text{group}} - 1 - 2 \cdot \text{bias}_{\text{elem}}\right)}_{\text{COORD\_OFFSET}_{\text{fmt}}}$$

### 2.2 全精度 S5 定点 `S.I.F` 与 `COORD_OFFSET` 总表（`P = LOCAL_W - 2 = 25, MAG_W = 30`）

| 精度族 | S5 幅值 `S / I / F`（参数化 / `P=25`） | `E_group_max` 来源 | `bias_elem` | `COORD_OFFSET` 计算（`I_group - 1 - 2·bias`） | `E_scale` 贡献 |
|---|---|---|---|---|---|
| **TF32** | `0 / 3 / P+2` (`I3 F27`) | 2-Lane MAX | `127` | `3 - 1 - 254 = -252` | `0`（`SC_NONE`） |
| **BF16** | `0 / 4 / P+1` (`I4 F26`) | 2-Lane MAX | `127` | `4 - 1 - 254 = -251` | `0`（`SC_NONE`） |
| **FP16** | `0 / 4 / P+1` (`I4 F26`) | 2-Lane MAX | `15` | `4 - 1 - 30 = -27` | `0`（`SC_NONE`） |
| **MXFP8 / MXFP6 (Q)** | `0 / 5 / P` (`I5 F25`) | 2-Lane MAX | `15`（统一对齐） | `5 - 1 - 30 = -26` | `E8M0` 无偏指数和 |
| **MXFP4** | `0 / 10 / P-5` (`I10 F20`) | `0`（无单元素指数） | `0` | `10 - 1 - 0 = +9` | `E8M0` 无偏指数和 |
| **NVFP4 / HiF4** | `0 / 12 / P-7` (`I12 F18`) | `0`（`14×8` 乘后 `I10×I2=I12`） | `0` | `12 - 1 - 0 = +11` | `E4M3` / `E6M2` 无偏指数和 |
| **INT8** | `0 / 18 / P-13` (`I18 F12`) | 旁路（`out_anchor = 0`） | — | — | `0` |

### 2.3 S5 减去前导零 `z` 与 S6 双向对齐协同

- **真实最高有效位指数 `out_compare_exp`**：设 `dp_lzd` 检测到 `out_magnitude[29:0]` 存在 `z` 个前导零（`0 ≤ z ≤ 29`），则真实最高有效位 `1` 位于 bit `(MAG_W - 1) - z`，其精确指数为：
  $$\text{out\_compare\_exp} = \text{out\_anchor} - z$$
- **无效/特殊值屏蔽**：仅当 `group_exp_valid = magnitude_active & (special_d == 0) & ~r4_is_int8` 时输出上述两项指数，否则均清零。S5 额外寄存 `out_finite_nonzero`，S6 用该标志及参与掩码控制 `E_max`。
- **为什么 S5 同时输出 `out_anchor` 和 `out_compare_exp`？**
  1. **S6 竞选 `E_max` 用 `out_compare_exp`**：确保任意 Group 内部的抵消前导零不会虚高全局最大指数 `E_max`；
  2. **S6 双向移位用 `out_anchor`**：直接计算 `net_shift = out_anchor - E_max`——
     - 对胜出组（`E_max = out_anchor - z`），`net_shift = +z > 0`，`dp_bidir_shift` **左移 `z` 位**直接消掉前导零并顶格对齐；
     - 对较小指数的组（`out_anchor < E_max`），`net_shift < 0`，`dp_bidir_shift` **右移 `E_max - out_anchor` 位**直接对齐到 `E_max`。
  - 由此在 S5 **完全不需要 30-bit 归一化桶形移位器**，把“去前导零左移”和“全局对齐右移”在 S6 合并为**唯一一次双向移位**。

## 3. 设计亮点总结

- **消除 S5 冗余减法器与 `out_z` 端口**：Group 在 S5 一次性输出 `out_anchor`（容器 MSB）与 `out_compare_exp`（真实 MSB），不再向 S6 传递 `z` 并在 S6 重复做减法。
- **LZD 仅计数、不移位**：S5 不放置 30-bit 桶形移位器，消除前导零的左移与全局对齐的右移在 S6 合并为**单次双向移位**，整机少一级宽桶形移位器。
- **INT8 零污染旁路与 `18+12` 位布局**：INT8 下 18-bit 组整数幅值位于 `out_magnitude[29:12]`（高 18 位），低 12 位 `[11:0]`（`INT_GROUP_F = 12`）门控置零，跳过 Scale 乘法与 LZD；进入 S6 前由 `dp_top` 按固定连线重排为 `{14'd0, out_magnitude[29:12], 4'd0}` 以与 INT32 累加器 `C` 对齐（详见 [global_shift.md](global_shift/global_shift.md)）。
