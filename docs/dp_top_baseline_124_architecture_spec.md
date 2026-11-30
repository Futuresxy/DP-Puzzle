# 基础多精度点积单元（`dp_top` 传统 1:2:4 配比）八级流水架构规范与 RTL 优化分析

> **适用范围**：基础多精度点积单元 `dp_top`（`T8H16Q32E64`，以 FP16/BF16 $K=16$ 为基准呈现经典的 **H16 : Q32 : E64 = 1 : 2 : 4** 算力配比，含 TF32 $K=8$ 为 **0.5 : 1 : 2 : 4**）。所有混合配比顶层（`E96`、`E128`、`E192`、`E256`、`Q64E64`、`Q64E128`、`Q96E192`、`Q128E256`）及专用低精度顶层（`E64`、`Q32E64`）均以本架构的 8 级流水、S5 Group Token 契约及 S6–S8 全局后端为基座扩展。
> **对应 RTL 源码**：[src/verilog/files.f](file:///home/songxy/workspace/DP-Puzzel/src/verilog/files.f) · 顶层 [dp_top.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/top/dp_top.v) · 组级 [dp_group.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/group/dp_group.v) · 通道级 [dp_lane.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/lane/dp_lane.v)

---

## 1. 架构总览与 1:2:4 算力配比层次

### 1.1 物理层级与算力配比分解

单个 `dp_top` 是一条**固定 8 级流水（`L = 8`）、启动间隔 `II = 1`、无输出反压**的标量融合乘加点积单元，每周期原子接收一笔 $(A, B, C)$ 请求并计算：

$$D = \text{Round}_{\text{FP32\_RNE / INT32}}\!\left(\sum_{g=0}^{G-1} \left(\text{scale}_{A,g} \cdot \text{scale}_{B,g} \sum_{i \in \text{Group } g} A_{g,i} \cdot B_{g,i}\right) + C\right)$$

在默认配置 `K_FP16 = 16`、`LOCAL_W = 28`、`GLOBAL_W = 40` 下，硬件按 **DP Top $\rightarrow$ 4 个 Group $\rightarrow$ 每组 2 条 Lane（共 8 条 32-bit Lane）** 组织：

| 精度族 | 支持的数据格式（`in_a/b_datatype`） | 单元素位宽 | 单 Lane 容量（32b 容器） | 单 Group 容量（2 Lanes = 64b） | 单 DP 容量（4 Groups = 256b） | 相对 FP16 算力配比 | 块缩放格式（每 Group 1 对 8b Scale） |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **T 族** | `TF32` (19b in 32b MSB) | 32b (19b 有效) | **T1** (1 MAC) | **T2** (2 MACs) | **T8** (8 MACs) | **0.5×** | `DP_SC_NONE` (无) |
| **H 族** | `FP16` (E5M10), `BF16` (E8M7) | 16b | **H2** (2 MACs) | **H4** (4 MACs) | **H16** (16 MACs) | **1×（基准）** | `DP_SC_NONE` (无) |
| **Q 族** | `MXFP8` (E4M3/E5M2), `MXFP6` (E3M2/E2M3), `INT8` | 8b (FP6 占高 6b) | **Q4** (4 MACs) | **Q8** (8 MACs) | **Q32** (32 MACs) | **2×** | MXFP8/6: `E8M0`；INT8: `NONE` |
| **E 族** | `MXFP4` (E2M1), `NVFP4` (E2M1), `HiF4` | 4b | **E8** (8 MACs) | **E16** (16 MACs) | **E64** (64 MACs) | **4×** | MXFP4: `E8M0`；NVFP4: `E4M3`；HiF4: `E6M2` + `e1/e2` |

### 1.2 模块层次与 8 级流水拓扑图

```mermaid
flowchart TB
  subgraph TOP["DP Top (dp_top.v) — T8 / H16 / Q32 / E64 (4 Groups + C)"]
    direction TB
    subgraph G03["4 × Group (dp_group.v) — 每组 T2 / H4 / Q8 / E16"]
      direction TB
      subgraph L01["2 × Lane per Group (dp_lane.v) — 每条 Lane T1 / H2 / Q4 / E8"]
        direction LR
        S1_L["S1: 紧凑解包\ndp_lane_unpack\n(2× Atom M16/E10/S4/Class8)"]
        S2_L["S2: 共享乘法与指数\ndp_mantissa_bank (2× HH/HL/LH/LL)\ndp_exponent_bank + Lane MAX"]
        S3_L["S3: 局部对齐 / E Pair 旁路\ndp_lane_align\n(4× 28b RTZ 右移 / 4× S10 E-Pair)"]
        S4_L["S4: Lane 4叶求和树\ndp_sum_tree (4→1, S31)\n+ T/H 补零 & E e2 左移融合"]
        S1_L --> S2_L --> S3_L --> S4_L
      end
      S1_G["S1: Scale 解包\ndp_scale_unpack A/B\n(I1F3 + signed8 无偏指数)"]
      S2_G["S2: 组公共 MAX & Scale 预乘\ndp_max_tree (2 Lanes → r_group)\n4×4 Scale 尾数积 + signed9 指数和"]
      S3_G["S3: 预计算组锚点 A_raw\nA_raw = r_group + scale_exp\n+ (M_group - 1 - F_group - 2*bias)"]
      S4_G["S4: Scale 系数与 A_raw 旁带传递"]
      S5_G["S5: 双 Lane 组和 + 14×8 Scale + LZD\ndp_sum_tree (2→1, S32) → abs(U31)\ndp_scale_multiply (14×8→U22) + dp_lzd\n输出 compare_exp = A_raw - z"]
      S1_G --> S2_G --> S3_G --> S4_G --> S5_G
      S2_L <-->|"组合候选 / in_group_max"| S2_G
      S4_L --> S5_G
    end
    S14_C["S1–S4: C 原编码延迟链\nc_raw_q[0..3] (32b)\nvalid_q[0..3] / last_q[0..3] / c_type_q[0..3]"]
    S5_C["S5: C 解包\ndp_c_unpack\n(U32 幅值 + A_raw_c, 无 LZD)"]
    S6_T["S6: 5 源全局对齐\ndp_global_align\n5 源 E_max + 5× 39b 双向移位\n(net = A_raw - E_max) + 补码恢复 (S40)"]
    S7_T["S7: 5 源 CSA 压缩与唯一 CPA\ndp_final_csa_sum\n4 Groups 4:2 CSA + C 3:2 CSA\n→ 唯一 43b CPA (S43)"]
    S8_T["S8: FP32 归一化 RNE 舍入 / INT32 输出\ndp_fp32_round\n43b abs + LZD + RNE 舍入 + 特殊值仲裁"]
    S14_C --> S5_C --> S6_T
    S5_G --> S6_T
    S6_T --> S7_T --> S8_T
  end
```

### 1.3 全局握手、复位与门控契约

1. **原子输入握手**：仅当 `rst_n & in_a_valid & in_b_valid & in_c_valid & tuple_legal` 为真时，`req_fire = 1`，三路 `out_{a,b,c}_ready` 同拍拉高接收请求；任一路缺失或类型元组非法时仅注入气泡（`valid = 0`），不阻塞已在流水线内的事务。
2. **时序边界**：在时钟上升沿 $n$ 接收请求并写入 **S1** 寄存器；依次推进至上升沿 $n+7$ 更新 **S8** 输出寄存器（`out_valid = valid_q[7]`，`out_d`），固定延迟 `L = 8` 拍。
3. **复位与数据保持**：同步低有效复位 `rst_n` 仅连接控制寄存器（`dp_lib_DFFRU` / `dp_lib_DFFRE`），清除各级 `valid` / `last` / `c_datatype`；所有数据通路寄存器统一使用无复位带使能的 `dp_lib_DFFE`，当对应阶段 `valid == 0` 或特定精度下子字段闲置时，`in_en = 0` 保持原值以降低翻转功耗。

---

## 2. 八级流水（S1–S8）从输入到输出计算流程详述

> **定点记号约定**：
> - `S0IiFf` 表示无符号定点幅值（总位宽 $i + f$，数值为 $\text{mag} \times 2^{\alpha - f}$）；若带独立符号位则记作 `SM S1IiFf`（1 位独立符号 + $i$ 位整数 + $f$ 位小数）。
> - `TC S1IiFf` 表示二补码有符号数（1 位符号**不包含在 $I$ 内**，总位宽 $1 + i + f$，数值为 $q \times 2^{\alpha - f}$）。
> - 默认参数：`K_FP16 = 16`（`GROUPS = 4`），`LOCAL_W = 28`（局部基准小数位 $P = \text{LOCAL\_W} - 2 = 26$），`GLOBAL_W = 40`（全局基准小数位 $F_g = \text{GLOBAL\_W} - 2 = 38$）。

---

### Stage 1（S0 $\rightarrow$ S1）：紧凑原子解包、特殊值分类与 Scale 解包

#### 1) Lane 层（[dp_lane.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/lane/dp_lane.v) $\rightarrow$ [dp_lane_unpack.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/unpack/dp_lane_unpack.v) $\rightarrow$ [dp_lane_operand_unpack.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/unpack/dp_lane_operand_unpack.v) $\rightarrow$ [dp_unpack_atom.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/unpack/dp_unpack_atom.v)）
- **输入**：单侧 32-bit 原始向量 `in_a[31:0]` / `in_b[31:0]`、格式 `in_datatype[3:0]`、HiF4 共享指数 `in_e1[1:0]`（每 4 个 FP4 元素共享 1 bit）和 `in_e2`（每 8 个 FP4 元素共享 1 bit）。
- **核心计算**：
  - 将 32-bit Lane 切分为 **2 个 16-bit Half-Lane Atom（`ATOM_INDEX = 0, 1`）**，每个 Atom 组合解码为固定紧凑布局 **`M16 / E10 / S4 / Class8 / sNaN4`（每 Atom 42 bits，单侧 Lane 共 84 bits）**，不展开为冗余的 $8 \times 23 = 184$ bits 宽结构：
    - **T / H 浮点（`TF32`, `FP16`, `BF16`）**：每个 Atom 存放 1 个元素（`TF32` 仅使用 Atom 0，提取 `[31:13]`）。恢复正规数隐含位 `1`（非正规数隐含位 `0`，有效指数置 `1`），保留原偏置（TF32/BF16 `bias=127`，FP16 `bias=15`）。特殊值（`NaN` / `Inf`）在原编码上一次性判定并写入 2-bit `class`（`ZERO=0, FINITE=1, INF=2, NAN=3`）与 1-bit `sNaN`，数值槽置安全占位 `M=0, E=1`。
    - **Q 浮点（`MXFP8 E4M3/E5M2`, `MXFP6 E3M2/E2M3`）**：每个 Atom 存放 2 个元素（占 `M16` 的低 8 位 = $2 \times \text{U4}$，`E10` = $2 \times \text{U5}$）。恢复隐含位并将 2 位小数的格式（`E5M2`, `E3M2`）低补 1 个零，**统一为 4-bit `S0I1F3` 幅值**；有效指数加上偏置差（`15 - bias_fmt`）**统一重编码到 `bias = 15` 的 5-bit 无符号指数 U5**。
    - **E 定点系数（`MXFP4`, `NVFP4`, `HiF4`）**：每个 Atom 存放 4 个 4-bit 元素（`M16` = $4 \times \text{U4}$）。`MXFP4 / NVFP4` 将 3-bit E2M1 payload 查表映射为 4-bit `S0I3F1` 整数系数 `{0, 1, 2, 3, 4, 6, 8, 12}`（指数置 0）；`HiF4` 将 3-bit payload 按共享 `in_e1[ATOM_INDEX]` 左移 0 或 1 位，形成 4-bit `S0I2F2` 幅值，并将 `in_e2` 存入 `E10` 的 bit 0。
    - **整数（`INT8`）**：每个 Atom 存放 2 个 8-bit 元素（`M16` = $2 \times \text{U8}$），提取符号位并求二补码绝对值（保留 `abs(-128) = 128` 完整 8 位无符号幅值 `S0I8F0`）。
- **S1 寄存边界与精度门控（`PRECISION_GATING = 1`）**：
  - `ff_s0_s1_valid`、`ff_s0_s1_type_s1`（`r1_valid`, `r1_datatype`）。
  - 在 `dp_lane_operand_unpack.v` 中，每个 Atom 拆分寄存：
    - `ff_s0_s1_mantissas`（16b）；
    - `ff_s0_s1_exponent_low`（1b，Q/T/H 与 HiF4 `e2` 共用）与 `ff_s0_s1_exponent_upper`（9b，**E 模式下关闭时钟使能**，读取时恢复 0）；
    - `ff_s0_s1_signs`（4b）；
    - `ff_s0_s1_class_low`（4×1b，区分 ZERO/FINITE）与 `ff_s0_s1_class_high`（4×1b）+ `ff_s0_s1_signaling`（4b，**后两者在无特殊值的 E 模式下关闭时钟使能**）。

#### 2) Group 层（[dp_group.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/group/dp_group.v) $\rightarrow$ [dp_scale_unpack.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/unpack/dp_scale_unpack.v)）
- **核心计算**：对本 Group 的 8-bit `in_scale_a` 和 `in_scale_b` 解包（启用 `UNBIASED_EXPONENT = 1`）：
  - 幅值（4-bit `S0I1F3`）：`E8M0` / `NONE` 输出单位值 `4'b1000`（1.0）；`E6M2` 输出 `{1'b1, frac[1:0], 1'b0}`；`E4M3` 输出 `{|exp, frac[2:0]}`；若为 NaN 则幅值隔离为 0。
  - 无偏指数（8-bit `signed8`，范围 `[-127, 127]`）：`E8M0` 为 `in_data - 127`；`E6M2` 为 `exp - 48`；`E4M3` 为 `max(exp, 1) - 7`；`NONE` 为 `0`。
- **S1 寄存边界**：`ff_s0_s1_valid`、`ff_s0_s1_type_q_0`、`ff_s0_s1_sa/sb`（2×4b 幅值）、`ff_s0_s1_ea/eb`（2×8b 无偏指数）、`ff_s0_s1_nan_s1`（1b Scale NaN）。

#### 3) DP Top 层（[dp_top.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/top/dp_top.v)）
- **核心计算与寄存**：判定 `tuple_legal` 与 `req_fire`；通过 `ff_s0_s1_valid`、`ff_s0_s1_last`、`ff_s0_s1_c_datatype`、`ff_s0_s1_c_raw` 捕获 `valid_q[0]`、`last_q[0]`、`c_type_q[0]` 和 32-bit 原始 `c_raw_q[0]`。

---

### Stage 2（S1 $\rightarrow$ S2）：共享尾数乘法 Bank、指数相加与组公共 MAX

#### 1) Lane 层（[dp_lane.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/lane/dp_lane.v)、[dp_mantissa_bank.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/lane/dp_mantissa_bank.v)、[dp_exponent_bank.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/lane/dp_exponent_bank.v)）
- **子步骤 A — 逐元素配对分类归约（`dp_lane_unpack.v` S2 组合区）**：
  - 将 A/B 同索引槽位的 `r1_a_classes` 与 `r1_b_classes` 配对（绝不先跨元素 OR 再配对，防止不同槽位的 `0` 与 `Inf` 误判为 `0*Inf`），生成 8-bit 乘积符号 `product_negative_d`（`a_sign ^ b_sign`）、8-bit 有限非零活动掩码 `product_active_d`、4-bit `lane_special_flags_d`（`{nan, invalid, pos_inf, neg_inf}`）及全负标志 `all_products_negative_d`。
- **子步骤 B — 共享无符号尾数乘法器 Bank（`dp_mantissa_bank.v`）**：
  - 每条 Lane 实例化 **2 个物理乘法 Bank（`bank_index = 0, 1`）**，每个 Bank 包含 4 个无符号小乘法器：**`HH (8×8→16b)`、`HL (8×4→12b)`、`LH (4×8→12b)`、`LL (4×4→8b)`**。按 `r1_datatype` 互斥路由并隔离未用输入：

| 模式 | 单 Bank 激活的物理乘法叶 | 乘积重构方式 | 每 Lane 有效乘积数与定点格式（无符号） |
| :--- | :--- | :--- | :--- |
| **TF32** | 仅 Bank 0 的 `HH, HL, LH, LL` | `(HH << 8) + ((HL + LH) << 4) + LL` | 1 个 22-bit `S0I2F20` |
| **FP16** | Bank 0 & 1 的 `HH, HL, LH, LL` | 同上（每 Bank 重构 1 个 11×11 乘积） | 2 个 22-bit `S0I2F20` |
| **BF16** | Bank 0 & 1 的 `HH (8×8)` | `HH` 直接作为 16-bit 乘积（其余 3 叶输入置 0） | 2 个 16-bit `S0I2F14` |
| **Q (MXFP8/6)** | Bank 0 & 1 的 `LL (4×4)` 与 `LH (4×8)` | 偶元素走 `LL`，奇元素走 `LH` 低 4×4（`HH/HL` 置 0） | 4 个 8-bit `S0I2F6` |
| **E (MX/NV/HiF4)** | Bank 0 & 1 的全部 `HH, HL, LH, LL` | 4 个乘法叶各自独立计算 1 对 4×4 元素乘积 | 8 个 8-bit：MX/NV `S0I6F2`；HiF4 `S0I4F4` |
| **INT8** | Bank 0 & 1 的 `HH, HL, LH` | 偶元素走 `HH (8×8)`；奇元素拆高低 4b 走 `HL + (LH << 4)` | 4 个 16-bit `S0I16F0`（含 $128 \times 128 = 16384$） |

- **子步骤 C — 共享指数加法器 Bank 与 Lane 候选 MAX（`dp_exponent_bank.v` + `u_lane_exponent_max`）**：
  - 每个 Bank 含 1 个 8-bit 宽加法器（`u_wide_add`）和 1 个 5-bit 窄加法器（`u_narrow_add`）：T/H 用宽加法器算 9-bit 偏置指数和；Q 偶元素用宽加法器、奇元素用窄加法器算 6-bit 偏置指数和；HiF4 仅用 Bank 0 宽加法器低位算 2-bit $p = e_{2,a} + e_{2,b} \in \{0, 1, 2\}$。
  - **跨 Lane MAX 旁路（`BASELINE_V18 = 1`）**：仅 T/H/Q 的有限非零项（`exponent_max_active`）送入 8 输入 `dp_max_tree` 求 `out_candidate[8:0]`；**E 模式的 `exponent_max_active` 强制置 0，不参与跨 Lane MAX**。
- **S2 寄存边界与分段门控**：
  - `g_product_register[0..7]`：每个乘积槽拆分为低 8 位 `ff_s1_s2_product_low`（激活槽使能）与高 14 位 `ff_s1_s2_product_upper`（**仅非 E 模式激活槽使能**，E 模式下高 14 位门控关闭并读出 0）。
  - 指数寄存拆分：非 E 模式使能 `ff_s1_s2_exponents`（$8 \times 9 = 72\text{b}$）；HiF4 模式仅使能 2-bit `ff_s1_s2_hif4_exponent`（`r2_hif4_exponent`）。
  - 其余寄存器：`ff_s1_s2_valid`、`ff_s1_s2_negative`（8b）、`ff_s1_s2_active`（8b）、`ff_s1_s2_anchor_s2`（9b，捕获 Group 返回的公共 `in_group_max`）、`ff_s1_s2_type_s2`（4b）、`ff_s1_s2_special_s2`（4b）、`ff_s1_s2_all_negative_s2`（1b）。

#### 2) Group 层（[dp_group.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/group/dp_group.v)）
- **核心计算**：
  1. 2 输入 `u_group_exponent_max`（`dp_max_tree`）对两条 Lane 的 `out_candidate` 求组内公共最大偏置指数和 `exponent_max_lane_anchor[8:0]`（即 $r_{\text{group}}$），同拍回送两条 Lane 并捕获到 Group 的 `ff_s1_s2_group_max`（`r2_group_max`）。
  2. `u_scale_pair_mul`（4×4 无符号乘法）计算 `coeff_d = scale_a_magnitude_q * scale_b_magnitude_q`（8-bit `S0I2F6`）；同时将两个 `signed8` 无偏 Scale 指数符号扩展相加得 `scale_exponent_sum_d`（9-bit `signed9`）。
- **S2 寄存边界**：`ff_s1_s2_valid`、`ff_s1_s2_type_q_1`、`ff_s1_s2_coeff_q_1`（8b）、`ff_s1_s2_scale_exp_q_1`（9b）、`ff_s1_s2_scale_nan_q_1`（1b）、`ff_s1_s2_group_max`（9b）。

#### 3) DP Top 层
- `c_raw_q[1]`、`valid_q[1]`、`last_q[1]`、`c_type_q[1]` 流水寄存推进。

---

### Stage 3（S2 $\rightarrow$ S3）：局部幅值对齐 / E 窄 Pair 固定坐标旁路与 Group $A_{\text{raw}}$ 预计算

#### 1) Lane 层（[dp_lane_align.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/lane/dp_lane_align.v) + [dp_rtz_shift.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/arithmetic/dp_rtz_shift.v)）
- **核心计算（4 个并行通道 `pair_index = 0..3`，生成 4 个 29-bit 二补码叶子 `LEAF_W = 29`）**：
  - **路径 1 — T / H / Q 浮点局部对齐**：
    1. 将第 `pair_index` 个无符号乘积左移对齐到 28-bit 窗口 `LOCAL_W = 28` 的小数位 $P = 26$（即 `shift_input = product << (26 - F_product)`，格式统一为 `S0I2F26`）。
    2. 计算相对组公共最大指数的非负右移距离：$\Delta_i = \text{r2\_group\_anchor} - \text{r2\_product\_exponents}[i]$（非活动槽置 0）。
    3. 经 28-bit 逻辑右移器 `u_local_align_shift`（`dp_rtz_shift`，当 $\Delta_i \ge 28$ 时饱和清零，丢弃低位即实现向零舍入 RTZ）。
    4. 右移后根据 `r2_product_negative[i]` 恢复二补码符号，输出 29-bit `TC S1I2F26` 叶子。
  - **路径 2 — E 模式固定坐标窄 Pair 旁路（`E_FIXED_COORD = 1`）**：
    1. 每个通道取相邻 2 个 8-bit 无符号乘积（`2*pair_index` 与 `2*pair_index+1`），先在 10-bit 容器（`DP_E_PAIR_W = 10`）内按各自符号转为二补码并相加：`pair_sum = pair_a + pair_b`（MX/NV 为 `TC S1I7F2`，HiF4 为 `TC S1I5F4`）。
    2. **完全旁路 28-bit 右移器**（将 `shift_input` 强制置 0 以隔离移位器翻转）：直接将 10-bit `pair_sum` 高位符号扩展 2 位（`DP_E_GUARD = 2`，为 S4 左移 `0..2` 位预留增长空间）、低位拼接 17 个结构零（`E_LEAF_PAD = 29 - 12 = 17`），形成 29-bit 叶子 `pair_leaf = {{2{pair_sum[9]}}, pair_sum, 17'b0}`（MX/NV `TC S1I9F19`，HiF4 `TC S1I7F21`）。
  - **路径 3 — INT8 固定坐标旁路**：
    - 16-bit 无符号乘积左移 13 位（低补 13 个结构零）并按符号转二补码，形成 29-bit `TC S1I15F13` 叶子，同样将右移器输入置 0。
- **S3 寄存边界与分段门控**：
  - `g_leaf_register[0..3]`：每个 29-bit 叶子拆分为**高 12 位 `ff_s2_s3_leaf_upper`（`E_LEAF_W = 12`，所有格式均使能）**与**低 17 位 `ff_s2_s3_leaf_lower`（`E_LEAF_PAD = 17`，E 模式下关闭时钟使能并在读出端恢复 17'b0）**。
  - 旁带寄存：`ff_s2_s3_valid`、`ff_s2_s3_hif4_exponent`（2b，仅 HiF4 使能）、`ff_s2_s3_anchor_s3`（9b）、`ff_s2_s3_type_s3`（4b）、`ff_s2_s3_special_s3`（4b）、`ff_s2_s3_all_negative_s3`（1b）。

#### 2) Group 层（[dp_group.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/group/dp_group.v)）
- **核心计算 — 提前预计算组原始指数锚点 $A_{\text{raw}}$**：
  - 在 S3 提前将 `r2_group_max`、已去偏的 `scale_exp_q[1]` 与各格式常量偏移 $(M_{\text{group}} - 1 - F_{\text{group}} - 2 \times \text{element\_bias})$ 相加：
    $$A_{\text{raw}} = r_{\text{group}} + \text{scale\_exp\_sum} + (30 - F_{\text{group}} - 2 \times \text{bias})$$
    其中 E 模式下 $r_{\text{group}} = 0$、`element_bias = 0`，HiF4 的 `e2` 已在 Lane 内融入定点系数，故 $F_{\text{group}}$ 与 NVFP4 相同（均为 $P - 7 = 19$，常数项为 $30 - 19 = 11$；MXFP4 $F_{\text{group}} = P - 5 = 21$，常数项为 $30 - 21 = 9$）。
- **S3 寄存边界**：`ff_s2_s3_raw_anchor`（10-bit `signed10` `r3_raw_anchor`）、`ff_s2_s3_valid`、`ff_s2_s3_type_q_2`、`ff_s2_s3_coeff_q_2`、`ff_s2_s3_scale_exp_q_2`、`ff_s2_s3_scale_nan_q_2`。

#### 3) DP Top 层
- `c_raw_q[2]`、`valid_q[2]`、`last_q[2]`、`c_type_q[2]` 流水寄存推进。

---

### Stage 4（S3 $\rightarrow$ S4）：Lane 4 叶平衡求和树与局部坐标融合

#### 1) Lane 层（[dp_lane.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/lane/dp_lane.v) $\rightarrow$ [dp_sum_tree.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/arithmetic/dp_sum_tree.v)）
- **核心计算**：
  1. **4 叶平衡有符号求和树（`u_lane_sop_tree`）**：将 4 个 29-bit 二补码叶子 `r3_aligned_leaves` 经两级加法树（29b+29b$\rightarrow$30b，30b+30b$\rightarrow$31b）无损相加为 31-bit（`LANE_SOP_W = 31`）`lane_sum_d`。
  2. **S4 输出坐标归一化 / HiF4 `e2` 融合**：
     - `TF32`（仅 1 叶有效，无树增长）：`lane_sum_d << 2` $\rightarrow$ `TC S1I2F28`；
     - `FP16 / BF16`（仅 2 叶有效，1 位树增长）：`lane_sum_d << 1` $\rightarrow$ `TC S1I3F27`；
     - `MXFP8 / MXFP6`（4 叶有效，2 位树增长）：`lane_sum_d` 直通 $\rightarrow$ `TC S1I4F26`；
     - `MXFP4 / NVFP4`：固定左移 2 位 `lane_sum_d << 2`，将 `S1I9F19` 推至 `TC S1I9F21`（高 14 位有效 `S1I9F4`，低 17 位为 0）；
     - `HiF4`：按 `r3_hif4_exponent`（$p = e_{2,a} + e_{2,b} \in \{0, 1, 2\}$）动态左移 `lane_sum_d << p`（消耗 S3 预留的 2 位符号扩展 guard，把 $2^p$ 融合进定点幅值），与 MX/NV **统一为 `TC S1I9F21`（高 14 位 `S1I9F4`，低 17 位为 0）**；
     - `INT8`：`lane_sum_d` 直通 $\rightarrow$ `TC S1I17F13`。
- **S4 寄存边界**：`ff_s3_s4_valid`（`out_valid`）、`ff_s3_s4_out_sop`（31b `out_sop`）、`ff_s3_s4_out_anchor`（9b `out_anchor`）、`ff_s3_s4_special_s4`（4b `out_special`）、`ff_s3_s4_out_all_negative`（1b `out_all_negative`）。

#### 2) Group 与 DP Top 层
- Group 将 `r3_raw_anchor` 寄存至 `r4_raw_anchor`（`ff_s3_s4_raw_anchor`），并推进 `valid_q[3]`、`type_q[3]`、`coeff_q[3]`、`scale_exp_q[3]`、`scale_nan_q[3]`。
- DP Top 将 `c_raw_q[2]` 寄存至 `c_raw_q[3]`（`ff_s3_s4_c_raw`），推进 `valid_q[3]`、`last_q[3]`、`c_type_q[3]`。

---

### Stage 5（S4 $\rightarrow$ S5）：Group 双 Lane 规约、14×8 Scale 注入、LZD、$\text{compare\_exp}$ 与 C 解包

#### 1) Group 层（[dp_group.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/group/dp_group.v) $\rightarrow$ [dp_scale_multiply.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/arithmetic/dp_scale_multiply.v) + [dp_lzd.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/arithmetic/dp_lzd.v)）
- **子步骤 A — 双 Lane 求和与符号/幅值分离**：
  - `u_group_sop_add`（`dp_sum_tree #(N=2, W=31)`）将两条 Lane 的 31-bit SOP 相加为 32-bit（`GROUP_W = 32`）有符号组和 `group_sum`（整数位 $I$ 增加 1 位，小数位 $F$ 不变）。
  - 分离符号 `group_negative = group_sum[31]`（若 `group_sum == 0` 且两条 Lane 的 `all_negative` 均为 1，则根据 IEEE 负零加负零规则保留 `negative_d = 1`）与无符号绝对值 `absolute_sop = group_negative ? -group_sum : group_sum`。
- **子步骤 B — 14×8 紧凑无符号 Scale 尾数乘法（仅 `NVFP4 / HiF4` 启用）**：
  - 在 `NVFP4 / HiF4` 下，`absolute_sop` 的低 17 位（`STRUCTURAL_DROP = 32 - 15 = 17`）恒为结构零，有效幅值仅占 `[30:17]` 共 **14 bits（`SCALE_MAG_W = 14`，`S0I10F4`）**。
  - 当 `inject_scale = 1` 时，截取 `compact_mag = absolute_sop[30:17]` 与 8-bit `coeff_q[3]`（`S0I2F6`）送入 `u_group_scale_mul`（14×8 无符号乘法器），产生 **22-bit 精确乘积 `scale_product`（`S0I12F10`）**，随后低位补 9 个零（`SCALE_LOW_PAD = 31 - 22 = 9`）装入 31-bit Group 幅值容器 `magnitude_d[30:0]`（`S0I12F19`）。
  - 其余所有格式（`TF32`, `FP16`, `BF16`, `MXFP8/6`, `MXFP4`, `INT8`）将乘法器输入隔离为 0，直接旁路取 `magnitude_d = absolute_sop[30:0]`。
- **子步骤 C — 31-bit LZD 与最高有效位比较指数 $\text{compare\_exp}$**：
  - `u_group_leading_detect`（`dp_lzd #(W=31)`）检测 `magnitude_d[30:0]` 的前导零个数 `z_d[4:0]`（0..30）及非零标志 `magnitude_active`（**注意：S5 只计数，不对 `magnitude_d` 做动态左移**）。
  - 合并两条 Lane 的特殊值标志与 Scale NaN（若 `coeff_q[3] == 0` 且存在 `±Inf` 则置 `invalid`）。
  - 生成 S5 Group Token 的两个指数坐标（10-bit `signed10`）：
    - 物理 MSB 锚点：`anchor_d = (magnitude_active & (special_d == 0) & (type != INT8)) ? r4_raw_anchor : 10'd0`；
    - 真实最高非零位指数（供 S6 求全局 $E_{\max}$）：
      $$\text{compare\_exp\_d} = A_{\text{raw}} - z_d$$
- **S5 寄存边界（Group 输出 Token）**：`ff_s4_s5_out_valid`、`ff_s4_s5_out_magnitude`（31b）、`ff_s4_s5_out_negative`（1b）、`ff_s4_s5_out_anchor`（10b $A_{\text{raw}}$）、`ff_s4_s5_compare_exp`（10b $A_{\text{raw}} - z$）、`ff_s4_s5_special`（4b）。

#### 2) DP Top 层 — Accumulator C 解包（[dp_c_unpack.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/unpack/dp_c_unpack.v)）
- **核心计算**：对延迟了 4 拍的 `c_raw_q[3]` 解包（`DETECT_LEADING_ZERO = 0`）：
  - **FP32 模式（`c_type_q[3] == 0`）**：提取符号 `c_negative_d`；若非特殊值，拼接隐含位 `{|exp, frac[22:0], 8'b0}` 形成 32-bit 幅值 `c_magnitude_d`（`S0I1F31`）；无偏锚点 $A_{\text{raw},c} = (\text{exp} == 0 \ ? \ 1 : \text{exp}) - 127 \in [-126, 127]$。**v1.8 合同不对 C 做 LZD**，非正规 C 保持 `0.xxx` 且 $\text{compare\_exp}_c = A_{\text{raw},c} = -126$。
  - **INT32 模式（`c_type_q[3] == 1`）**：取 32-bit 二补码绝对值 `c_magnitude_d`（`S0I32F0`，含 `-2^31` 的无符号绝对值 `2^31`），锚点置 0。
- **S5 寄存边界**：`ff_s4_s5_valid`（`valid_q[4]`）、`ff_s4_s5_last`（`last_q[4]`）、`ff_s4_s5_c_datatype`（`c_type_q[4]`）、`ff_s4_s5_c_negative`（1b）、`ff_s4_s5_c_magnitude`（32b）、`ff_s4_s5_c_anchor`（10b）、`ff_s4_s5_c_special`（4b）。

---

### Stage 6（S5 $\rightarrow$ S6）：全局 $E_{\max}$ 仲裁与单次双向合并移位

#### DP Top 层（[dp_top.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/top/dp_top.v) $\rightarrow$ [dp_global_align.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/top/common/dp_global_align.v) $\rightarrow$ [dp_bidir_shift.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/arithmetic/dp_bidir_shift.v)）
- **子步骤 A — 5 源统一容器静态落位（`GLOBAL_MAG_W = 39`）**：
  - 浮点模式下：4 个 Group 的 31-bit 幅值各自**低补 8 个零**扩展为 39-bit `{group_mag[30:0], 8'b0}`；C 的 32-bit 幅值**低补 7 个零**扩展为 39-bit `{c_mag[31:0], 7'b0}`（由于 $A_{\text{raw}}$ 定义在容器最高物理位 MSB，低位补零不改变 $A_{\text{raw}}$ 坐标！）。
  - 整数模式（`INT8 + INT32`）下：Group 的 31-bit 幅值先右移去掉 13 个局部低零（`INT_GROUP_F = 13`），再与 32-bit C 统一左移 7 位（`INT_GLOBAL_F = 7`，低补 7 个零），使 5 个整数源的小数点全部对齐在 bit 7（`S0I32F7`）。
- **子步骤 B — 5 源全局最大指数 $E_{\max}$ 仲裁（`u_global_anchor_max`）**：
  - 5 输入有符号 `dp_max_tree #(N=5, W=10)` 对所有 `active[i] = valid_q[4] & ~c_type_q[4] & (mag_i != 0) & (special_i == 0)` 的源比较 S5 预计算好的 `in_compare_exp[i]`（即 $e_i = A_{\text{raw},i} - z_i$），选出全局最大指数 $E_{\max} =$ `common_d[9:0]`。
- **子步骤 C — 单次双向合并移位（`dp_bidir_shift.v`）与二补码恢复**：
  - 对每个源 $i \in \{0..4\}$，若先左移 $z_i$ 位归一化、再按指数差 $d_i = E_{\max} - (A_{\text{raw},i} - z_i)$ 右移对齐，两步移位可代数合并为**单次有符号净移位**（11-bit `signed11` `net_shift`）：
    $$\text{net}_i = z_i - d_i = A_{\text{raw},i} - E_{\max}$$
  - **双向移位核心复用**：
    - 当 $\text{net}_i \ge 0$（`left_direction = 1`）：**左移** $\text{net}_i$ 位（因为 $E_{\max} \ge A_{\text{raw},i} - z_i \implies \text{net}_i \le z_i$，左移只消耗该源自身的前导零，绝不会移出有效高位）。利用恒等式 `(x << k) == reverse(reverse(x) >> k)`，通过前后静态位反转与右移路径**共用同一个 39-bit `dp_rtz_shift` 桶形右移核心**。
    - 当 $\text{net}_i < 0$（`left_direction = 0`）：**右移** $(-\text{net}_i)$ 位（移出低位直接丢弃，实现第二处架构级向零截断 RTZ；若 $-\text{net}_i \ge 39$ 则冲刷为 0）。
    - 整数模式（`in_integer = 1`）直接旁路移位器输出静态对齐后的 `magnitude`。
  - **恢复二补码**：移位完成后，根据 `in_negative[i]` 转为 40-bit（`GLOBAL_W = 40`）二补码有符号叶子 `leaves_d[i*40 +: 40]`（浮点为 `TC S1I1F38`，参考指数为 $E_{\max}$；整数为 `TC S1I32F7`）。同时计算全负零归约标志 `negative_zero_d = &negative_zero` 与 5 源特殊值归约 `special_d`。
- **S6 寄存边界**：`ff_s5_s6_valid`（`valid_q[5]`）、`ff_s5_s6_last`（`last_q[5]`）、`ff_s5_s6_c_datatype`（`c_type_q[5]`）、`ff_s5_s6_leaves`（$5 \times 40 = 200\text{b}$ `leaves_q`）、`ff_s5_s6_common_s6`（10b `common_s6_q`）、`ff_s5_s6_negative_zero_s6`（1b）、`ff_s5_s6_special_s6`（4b）。

---

### Stage 7（S6 $\rightarrow$ S7）：5 源进位保留压缩（4:2 + 3:2 CSA）与唯一最终 CPA

#### DP Top 层（[dp_top.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/top/dp_top.v) $\rightarrow$ [dp_final_csa_sum.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/arithmetic/dp_final_csa_sum.v) $\rightarrow$ [dp_csa_4to2.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/arithmetic/dp_csa_4to2.v) / [dp_csa_3to2.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/arithmetic/dp_csa_3to2.v)）
- **核心计算**：
  1. **符号扩展至完整增长位宽（`SUM_W = 43`）**：5 个 40-bit 有符号叶子相加最多增长 $\lceil \log_2(5) \rceil = 3$ 位，故先将 4 个 Group 叶子与 1 个 C 叶子各自符号扩展 3 位至 **43-bit 二补码**（浮点为 `TC S1I4F38`，整数为 `TC S1I35F7`）。
  2. **第一级 4:2 进位保留压缩（`u_group_compress`）**：将 4 个 43-bit Group 叶子通过两级级联的 `dp_csa_3to2`（纯按位异或 `a ^ b ^ c` 与多数表决左移 `((a&b)|(a&c)|(b&c)) << 1`，无横向进位链）压缩为等权的 2 行：`group_sum[42:0]` 与 `group_carry[42:0]`。
  3. **第二级 3:2 进位保留压缩（`u_c_compress`）**：将 `group_sum`、`group_carry` 与 43-bit `c_value` 通过一级 `dp_csa_3to2` 压缩为 `total_sum[42:0]` 与 `total_carry[42:0]`。
  4. **唯一最终进位传播加法（CPA）**：执行全级唯一一次 43-bit 加法 `sum_d = $signed(total_sum) + $signed(total_carry)`。
- **S7 寄存边界**：`ff_s6_s7_valid`（`valid_q[6]`）、`ff_s6_s7_last`（`last_q[6]`）、`ff_s6_s7_c_datatype`（`c_type_q[6]`）、`ff_s6_s7_sum`（43b `sum_q`）、`ff_s6_s7_common_s7`（10b `common_s7_q`）、`ff_s6_s7_negative_zero_s7`（1b）、`ff_s6_s7_special_s7`（4b）。

---

### Stage 8（S7 $\rightarrow$ S8）：FP32 归一化、RNE 舍入与特殊值 / INT32 输出选择

#### DP Top 层（[dp_top.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/top/dp_top.v) $\rightarrow$ [dp_fp32_round.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/arithmetic/dp_fp32_round.v)）
- **核心计算**：
  1. **操作数隔离与符号/幅值提取**：整数请求（`c_type_q[6] == 1`）将送往 `dp_fp32_round` 的 `float_sum` 置 0；浮点请求提取结果符号 `sign_value = sum_q[42] | ((sum_q == 0) & negative_zero_s7_q)` 与 43-bit 绝对值 `magnitude = sum_q[42] ? -sum_q : sum_q`。
  2. **43-bit LZD 与真实输出指数计算**：
     - `u_output_leading_detect`（`dp_lzd #(W=43)`）求出前导零 `leading[5:0]` 与非零标志 `active`，最高有效位索引为 `highest_bit_index = 42 - leading`。
     - 由于 `common_s7_q`（$E_{\max}$）对应 bit 38（`GLOBAL_MAG_W - 1 = 38`）的指数权重，bit 0（LSB）的指数权重为 $\text{lsb\_value} = E_{\max} - 38$，因此总和真实最高非零位的无偏指数为：
       $$\text{exponent\_value} = (E_{\max} - 38) + (42 - \text{leading})$$
  3. **正规数 / 渐进下溢非正规数对齐与 RNE（Round-to-Nearest-Even）舍入**：
     - 若 $\text{exponent\_value} \ge -126$（`normal_result = 1`）：目标是将最高位 `highest_bit_index` 对齐到 24-bit 有效数的最高位 bit 23（`DP_FP32_M - 1 = 23`），故右移量为 `shift_value = highest_bit_index - 23`。
     - 若 $\text{exponent\_value} < -126$（`normal_result = 0`，非正规数）：目标是将 LSB 对齐到 FP32 最小非正规数权位 $2^{-149}$，故右移量为 `shift_value = -149 - lsb_value`。
     - 当 `shift_value > 0` 时右移，提取首个被丢弃位 `guard`（索引 `shift_value - 1`）与更低位或归约 `sticky`（索引 `< shift_value - 1`），按 IEEE-754 RNE 规则计算进位：
       $$\text{round\_increment} = (\text{shift\_value} > 0) \land \text{guard} \land (\text{sticky} \lor \text{shifted\_magnitude}[0])$$
     - 舍入后若正规数发生 24-bit 尾数进位溢出（`rounded[24] == 1`），尾数右规 1 位且指数加 1（`exponent_after_carry`）；若加上偏置 127 后超出 `MAX_EXP = 127`，饱和为 `DP_FP32_INF`（`0x7f800000`）。
  4. **最终输出多路选择（`result_s8_d`）**：
     - **INT32 模式（`c_type_q[6] == 1`）**：直接截取 `sum_q[38:7]`（去掉低 7 个结构零后的 32-bit 二补码整数）；
     - **FP32 特殊值（`NaN` 或 `Invalid`）**：输出标准静默 NaN `32'h7fc00000`；
     - **FP32 无穷大（`pos_inf` 或 `neg_inf`）**：输出 `{neg_inf, 31'h7f800000}`；
     - **FP32 有限数**：输出 `{sign_value, finite_bits[30:0]}`。
- **S8 寄存边界**：`ff_s7_s8_valid`（`valid_q[7]` $\rightarrow$ `out_valid`）、`ff_s7_s8_last`（`last_q[7]` $\rightarrow$ `out_last`）、`ff_s7_s8_c_datatype`（`c_type_q[7]` $\rightarrow$ `out_d_datatype`）、`ff_s7_s8_out_d`（32b `out_d`）。

---

### 2.1 八级流水全精度定点坐标（`S / I / F`）与位宽速查总表

| 流水级 | 物理容器位宽 | TF32 | FP16 / BF16 | MXFP8 / MXFP6 | MXFP4 | NVFP4 / HiF4 | INT8 (+INT32) | 寄存器归属模块 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **S1 解包幅值** | 2×M16 + 2×E10 | `S0I1F10` (11b) | `I1F10` / `I1F7` | 4× `S0I1F3` (4b) | 8× `S0I3F1` (4b) | 8× `I3F1` / `I2F2` | 4× `S0I8F0` (8b) | `dp_lane_operand_unpack` |
| **S2 乘积幅值** | 8×22b (门控) | 1× `S0I2F20` (22b) | 2× `I2F20` / `I2F14` | 4× `S0I2F6` (8b) | 8× `S0I6F2` (8b) | 8× `I6F2` / `I4F4` | 4× `S0I16F0` (16b) | `dp_lane` (`ff_s1_s2_*`) |
| **S3 对齐叶子** | 4×29b (`LEAF_W`) | 1× `TC S1I2F26` | 2× `TC S1I2F26` | 4× `TC S1I2F26` | 4× `TC S1I9F19` (高12b) | 4× `S1I9F19` / `S1I7F21` | 4× `TC S1I15F13` | `dp_lane` (`ff_s2_s3_*`) |
| **S4 Lane SOP** | 31b (`LANE_SOP_W`) | `TC S1I2F28` | `TC S1I3F27` | `TC S1I4F26` | `TC S1I9F21` (高14b) | `TC S1I9F21` (高14b) | `TC S1I17F13` | `dp_lane` (`ff_s3_s4_*`) |
| **S5 Group Token** | 1b S + 31b Mag | `SM S1I3F28` | `SM S1I4F27` | `SM S1I5F26` | `SM S1I10F21` (高14b) | `SM S1I12F19` (高22b) | `SM S1I18F13` | `dp_group` (`ff_s4_s5_*`) |
| **S6 全局对齐叶** | 5×40b (`GLOBAL_W`) | `TC S1I1F38` | `TC S1I1F38` | `TC S1I1F38` | `TC S1I1F38` | `TC S1I1F38` | `TC S1I32F7` | `dp_top` (`ff_s5_s6_*`) |
| **S7 最终总和** | 43b (`SUM_W`) | `TC S1I4F38` | `TC S1I4F38` | `TC S1I4F38` | `TC S1I4F38` | `TC S1I4F38` | `TC S1I35F7` | `dp_top` (`ff_s6_s7_*`) |
| **S8 最终输出** | 32b (`out_d`) | IEEE FP32 (1/8/23) | IEEE FP32 (1/8/23) | IEEE FP32 (1/8/23) | IEEE FP32 (1/8/23) | IEEE FP32 (1/8/23) | `TC S1I31F0` (`[38:7]`) | `dp_top` (`ff_s7_s8_*`) |

---

## 3. RTL 代码审查与实测 PPA 瓶颈诊断

在 N12 工艺（TT / 0.7V / 85°C，1 GHz，ICG 开启）下，`dp_top`（v1.8 电气修复版 `dc_dp_top_11092301`）的实测基线数据如下：
- **总面积**：**`16,165.12 µm²`**（组合逻辑 `12,484.92 µm²` 占 **77.2%**，时序寄存器 `3,680.21 µm²` 占 **22.8%**，共 5,394 个触发器、148 个 ICG）。
- **模块层级面积分布**：4 个 `dp_group` 占 **`13,962.83 µm²` (86.38%)**，`u_global_alignment` (S6) 占 **`1,129.84 µm²` (6.99%)**，`u_fp32_output` (S8) 占 **`362.63 µm²` (2.24%)**，`u_final_sop_tree` (S7 CSA+CPA) 占 **`158.63 µm²` (0.98%)**，顶层 C 解包与管道占 **`551.19 µm²` (3.41%)**。
- **七类功能面积占比**：乘法 **24.15%**、SOP 累加树（含符号准备）**21.84%**、对齐移位 **17.07%**、解包 **16.02%**、指数处理 **11.19%**、Others **6.70%**、LZD/规格化/舍入 **3.04%**。
- **逐级 Setup 时序裕量（1 GHz，1.0 ns 周期，0.1 ns uncertainty）**：
  - **S4 $\rightarrow$ S5（全局最紧瓶颈）**：最差裕量仅 **`+0.0013 ps`**（34 / 278 个端点 `< 10 ps`），关键路径为 `lane SOP 寄存器 → group_sum → abs → 14×8 scale_mul → 31b LZD → compare_exp 寄存器`。
  - **S1 $\rightarrow$ S2**：最差裕量 **`+0.0039 ps`**，关键路径为 `S1 尾数/指数 → 乘法/指数 Bank + 跨 Lane MAX → S2 寄存器`。
  - **S5 $\rightarrow$ S6（大面积紧端点集中区）**：最差裕量 **`+0.0100 ~ 0.2215 ps`**，**218 个端点中有 175 个（80.3%）slack `< 10 ps`**！关键路径为 `S5 compare_exp → 5 源 MAX → net_shift 减法 → abs(net) → 39b 双向桶形移位 → 40b 二补码取负 → S6 leaves_q`。
  - **S7 $\rightarrow$ S8（高比例紧端点区）**：最差裕量 **`+0.0812 ps`**，**35 个端点中有 32 个（91.4%）slack `< 10 ps`**！关键路径为 `S7 43b sum_q → 43b 取负 abs → 43b LZD → shift_value 计算 → 44b 归一化移位 + 43 路 32b 比较器提取 Guard/Sticky → RNE 加 1 → S8 out_d`。
- **真实负载功耗诊断**：`dp_top` 运行 `BF16 (K16)` 为 `15.328 mW`、`MXFP8 (K32)` 为 `16.002 mW`、`MXFP4 (K64)` 为 `11.197 mW`（对比专用 `E64` 的 `7.036 mW`，两者动态功耗差额中 **71.60% 来自宽共享寄存器与时钟树翻转**）。

---

## 4. 下一步可落地的六大优化点（面向 `dp_top` 及全部扩展配比）

基于对当前 RTL 代码的逐行 Review 与上述 DC/Power 实测瓶颈，下一步可在**不改变 8 级流水（`L=8, II=1`）外部契约与数值精度**的前提下，从**关键路径解耦（Timing）**、**寄存器门控深化（Dynamic Power）**和**算术逻辑消冗（Area）**三个维度实施以下 6 项优化：

---

### 优化点 1：【S6 关键路径 & 面积优化】消除 S6 末端 5 个 40-bit 二补码取负加法器，将符号取反 `+1` 折叠进 S7 CSA

- **代码位置**：[dp_global_align.v:107-108](file:///home/songxy/workspace/DP-Puzzel/src/verilog/top/common/dp_global_align.v#L107-L108) 与 [dp_final_csa_sum.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/arithmetic/dp_final_csa_sum.v)（以及混合顶层的 [dp_mixed_global_align.v:150-151](file:///home/songxy/workspace/DP-Puzzel/src/verilog/top/common/dp_mixed_global_align.v#L150-L151) / [dp_mixed_csa_sum.v](file:///home/songxy/workspace/DP-Puzzel/src/verilog/arithmetic/dp_mixed_csa_sum.v)）。
- **当前 RTL 问题**：
  在 `dp_global_align.v` 的 S6 组合路径最末端，39-bit 双向桶形移位器输出 `result_magnitude` 后，为了转成 40-bit 二补码，每个源都执行了一次完整的 **40-bit 进位传播取负（Negation CPA）**：
  ```verilog
  assign out_leaves[source_index*(MAG_W+1)+:MAG_W+1] =
    in_negative[source_index] ? -$signed({1'b0, result_magnitude}) : $signed({1'b0, result_magnitude});
  ```
  这意味着在 5 源 MAX 树 + 11-bit 减法 + 11-bit 求绝对值 + 39-bit 桶形移位之后，还要串行经过一条 **40-bit 加 1 进位链**才能到达 `ff_s5_s6_leaves` 寄存器！这正是导致 S6 有 **175 / 218 个端点 slack `< 10 ps`** 的直接原因。
- **优化方案**：
  - 利用二补码恒等式 $-X = \sim X + 1$：
    1. **在 S6 末端仅做按位异或取反（1 级 XOR 门，零进位传播延迟）**：
       `one_comp_leaf = {in_negative[i], {MAG_W{in_negative[i]}} ^ result_magnitude}`，并将 5 个 `in_negative[4:0]`（每个负源欠下的 `+1` LSB 进位）寄存到 S6（仅 5 bits）。
    2. **在 S7 CSA / CPA 中吸收 `+1` 补偿项**：由于 `dp_csa_3to2` 的 `out_carry` 左移了 1 位（`out_carry[0]` 恒为 `1'b0`！），每一级 `3:2 CSA` 的 `out_carry[0]` 都有一个**天然空闲的最低位槽**，可以直接把 `in_negative[i]` 塞进 `carry` 行的 bit 0（或者将 5 个 `in_negative` 预相加为一个 3-bit 小常数加到 S7 最终 CPA 上）。
  - **预期收益**：**彻底砍掉 S6 关键路径末端的 5 个 40-bit 进位传播加法器**，S6 组合延迟直降约 15%~20%，同时省去 5 个 40-bit Incrementer 的组合面积与毛刺功耗。

---

### 优化点 2：【S6 关键路径优化】`dp_bidir_shift` 净移位方向与移位量并行减法，消除 11-bit 串行求补链

- **代码位置**：[dp_global_align.v:91-92](file:///home/songxy/workspace/DP-Puzzel/src/verilog/top/common/dp_global_align.v#L91-L92) 与 [dp_bidir_shift.v:21-22](file:///home/songxy/workspace/DP-Puzzel/src/verilog/arithmetic/dp_bidir_shift.v#L21-L22)。
- **当前 RTL 问题**：
  当前先在 `dp_global_align.v` 计算 11-bit 有符号减法 `net_shift = raw_anchor - out_anchor`，传入 `dp_bidir_shift.v` 后又串行执行了一次 11-bit 取负减法：
  ```verilog
  assign left_direction = ~in_net[NET_W-1];
  assign amount         = left_direction ? in_net : -in_net;
  ```
  即 `amount` 的最高位必须串行等待**两次 11-bit 进位传播减法**完成后才能驱动 39-bit 桶形移位器的控制端！
- **优化方案**：
  - 在 `dp_global_align.v`（或 `dp_bidir_shift.v`）中直接传入 `raw_anchor` 与 `out_anchor`（$E_{\max}$），**并行计算两个 11-bit 减法**：
    - `left_diff  = raw_anchor - out_anchor`（当 `raw_anchor >= out_anchor` 时为左移量）；
    - `right_diff = out_anchor - raw_anchor`（当 `raw_anchor < out_anchor` 时为右移量）；
    - `left_direction = ~left_diff[NET_W-1]`，`amount = left_direction ? left_diff : right_diff`。
  - **预期收益**：将桶形移位器控制端前的 **2 级串行 11-bit 加减器缩减为 1 级**，直接改善 S6 桶形移位器扇出控制端的到达时间（Arrival Time）。

---

### 优化点 3：【S5 全局第一关键路径优化（slack `+0.0013 ps`）】解耦 `group_sum` 串行求绝对值与 `14×8 Scale 乘法 → 31-bit LZD` 串行链

- **代码位置**：[dp_group.v:224-273](file:///home/songxy/workspace/DP-Puzzel/src/verilog/group/dp_group.v#L224-L273)。
- **当前 RTL 问题**：
  S4 $\rightarrow$ S5 是整个 `dp_top` 的全局最差时序路径（slack 仅 `1.3 fs`）。在 `dp_group.v` 中，S5 单拍内串行了 5 个算术级：
  $$\underbrace{\text{lane0 + lane1}}_{\text{32b CPA}} \rightarrow \underbrace{\text{-group\_sum}}_{\text{32b Negation CPA}} \rightarrow \underbrace{14 \times 8 \text{ Scale Mul}}_{\text{22b 乘法器}} \rightarrow \underbrace{\text{31b LZD}}_{\text{5 级编码树}} \rightarrow \underbrace{A_{\text{raw}} - z_d}_{\text{10b 减法器}}$$
- **优化方案（两项正交改进）**：
  1. **双路并行求和消除 32-bit 串行取负（Compound / Dual-Sum Adder）**：
     - `lane0` 与 `lane1` 都是 S4 寄存器直接输出（拍初即就绪）。并行计算正和 `pos_sum = lane0 + lane1` 与负和 `neg_sum = -lane0 - lane1`（或 `~(lane0 + lane1) + 1` 的复合加法器），用 `pos_sum[31]` 直接 2 选 1 MUX 选出 `absolute_sop`，**消去一条 32-bit 串行取负进位链**。
  2. **将 31-bit 旁路 LZD 与 `14×8` Scale 乘法 + 22-bit 窄 LZD 并行化**：
     - 注意 `14×8` 乘法器**仅在 `NVFP4 / HiF4`（`inject_scale == 1`）时使用**，而 T/H/Q/MXFP4 根本不用 `scale_product`！
     - 当前代码先用 `inject_scale` 在 `scale_product` 和 `absolute_sop` 之间做 31-bit MUX 得到 `magnitude_d`，再把 `magnitude_d` 送入单个 31-bit LZD，导致 **31-bit LZD 必须死等 `14×8` 乘法器完成**，而 T/H/Q 路径也被迫穿过 MUX 后再进 LZD。
     - **改进**：
       - 旁路支路（T/H/Q/MXFP4）：`absolute_sop[30:0]` 一算出立即直接进入 31-bit LZD（完全不等 `14×8` 乘法器）；
       - Scale 乘法支路（NVFP4/HiF4）：`scale_product[21:0]` 输出后仅需进一个更快的 **22-bit 窄 LZD**（参考 `dp_group_e.v` 的 `g_narrow_lzd`，因为低 9 位恒为 0，非零时 22-bit LZD 与 31-bit LZD 结果完全相等！）；
       - 最后仅对两个 LZD 输出的 **5-bit `z_d`** 用 `inject_scale` 做 2 选 1 MUX 后再去算 `anchor_d - z_d`！
  - **预期收益**：在 T/H/Q/MXFP4 下彻底绕开 `14×8` 乘法路径对 LZD 的拖累；在 NVFP4/HiF4 下用 22-bit 窄 LZD 替代 31-bit 宽 LZD，并省去一级 32-bit 串行取负 CPA，显著拉开 S5 的时序裕量。

---

### 优化点 4：【S8 关键路径与面积优化】重构 `dp_fp32_round.v`：收紧 32-bit 临时位宽并消除 43 路 32-bit Guard/Sticky 比较器阵列

- **代码位置**：[dp_fp32_round.v:43-76](file:///home/songxy/workspace/DP-Puzzel/src/verilog/arithmetic/dp_fp32_round.v#L43-L76)。
- **当前 RTL 问题**：
  1. `highest_bit_index` 和 `shift_value` 被声明为 `wire signed [31:0]`（32 位有符号整数），导致后续减法和移位器控制端都在做 32-bit 运算。实际上 `highest_bit_index` 范围仅为 `[0..42]`（7-bit 有符号即可），`shift_value` 范围在 `EXP_CALC_W = ANCHOR_W + 1 = 11` bits 内完全可容纳。
  2. 第 68–73 行的 `g_round_bits` 循环对 43 个 bit 逐位实例化了 **43 个 32-bit 相等比较器 `(bit_index == (shift_value - 1))` 和 43 个 32-bit 小于比较器 `(bit_index < (shift_value - 1))`**，并且还在循环外多算了一次 32-bit 减法 `shift_value - 1`！
- **优化方案**：
  1. 将 `highest_bit_index` 与 `shift_value` 位宽收紧为 `signed [EXP_CALC_W-1:0]`（默认 11-bit）。
  2. 当 `shift_value >= SUM_W + 1`（右移超过 44 位）时，`shifted_magnitude` 和 `guard` 必为 0，`sticky = |magnitude`；当 `1 <= shift_value <= SUM_W` 时，`shift_value` 只有 6 位有效值（`1..43`），只需用 6-bit 比较（或直接将 `{magnitude, 2'b0}` 右移 `shift_value - 1` 位以直接取得 `guard` 位），即可砍掉 **86 个 32-bit 宽比较器**！
  - **预期收益**：显著降低 `dp_fp32_round`（S8，当前 32/35 个端点 `< 10 ps`）的组合逻辑深度与面积。

---

### 优化点 5：【动态功耗与时钟树优化】补齐 S4 Lane SOP、S5 Group 幅值与 S1–S4 Scale 管道的细粒度精度门控

- **代码位置**：[dp_lane.v:324](file:///home/songxy/workspace/DP-Puzzel/src/verilog/lane/dp_lane.v#L324)、[dp_group.v:150-217](file:///home/songxy/workspace/DP-Puzzel/src/verilog/group/dp_group.v#L150-L217)、[dp_group.v:283](file:///home/songxy/workspace/DP-Puzzel/src/verilog/group/dp_group.v#L283)。
- **当前 RTL 问题**（实测 `dp_top` 与 `E64` 在 MXFP4 下动态功耗差额的 **71.60% 来自寄存器与 ICG**）：
  1. **S4 Lane SOP 寄存器（`ff_s3_s4_out_sop`，31-bit × 8 Lanes = 248 FFs）未做 E 模式低位门控**：
     - 在 `dp_lane.v` 中，S3 叶子寄存器 `g_leaf_register` 已经把低 17 位（`E_LEAF_PAD = 17`）在 E 模式下门控关闭；但紧接着 S4 的 `ff_s3_s4_out_sop` 却用一个完整的 31-bit `dp_lib_DFFE` 寄存了全部 31 位！在 E 模式下，S4 输出 `out_sop` 的低 17 位（`LANE_SOP_W - 14 = 17` bits）同样恒为结构零。将 `ff_s3_s4_out_sop` 拆分为高 14 位（`in_en = rst_n & r3_valid`）和低 17 位（`in_en = rst_n & r3_valid & ~r3_is_e`，读出端在 `r4_is_e` 时掩码为 0），可直接在 E 模式下**关闭 $8 \times 17 = 136$ 个触发器**！
  2. **S5 Group 幅值寄存器（`ff_s4_s5_out_magnitude`，31-bit × 4 Groups = 124 FFs）未做低位分段门控**：
     - 在 `dp_group.v` 中，`out_magnitude[30:0]` 在 `MXFP4` 模式下低 17 位恒为 0，在 `NVFP4 / HiF4` 模式下低 9 位（`SCALE_LOW_PAD = 9`）恒为 0，在 `INT8` 模式下低 13 位恒为 0。将其按 `[30:22]`（14b，常开）、`[21:14]`（8b，`MXFP4` 关闭）、`[13:0]`（9b，`E` 模式全部关闭）分段门控，可在 E 模式下再**关闭 36~68 个触发器**。
  3. **S1–S4 Scale 旁带管道寄存器在非块缩放模式（`TF32 / FP16 / BF16 / INT8`）下未做精度门控**：
     - 在 `dp_group.v` 中，4 级 Scale 寄存器（S1 的 `sa/sb/ea/eb/nan_s1`，S2–S4 的 `coeff_q[1..3]`、`scale_exp_q[1..3]`、`scale_nan_q[1..3]`，每 Group 共 78 个 FFs，4 Groups 共 **312 个触发器**）的使能条件仅写了 `rst_n & valid_q[k]`！
     - 实际上，当请求为 `TF32 / FP16 / BF16 / INT8`（`in_scale_datatype == DP_SC_NONE`）时，根本不需要 Scale 指数与尾数；且当请求为 `MXFP8 / MXFP6 / MXFP4`（`E8M0` Scale）时，Scale 尾数恒为 `1.0`，根本不需要 `sa/sb` 和 8-bit `coeff_q[1..3]`！
     - 为 Scale 指数管道加上 `has_scale` 使能、为 Scale 尾数系数管道加上 `has_fractional_scale`（仅 `NVFP4 / HiF4`）使能，可在 `BF16` 和 `MXFP8` 负载下直接关停数百个无谓翻转的旁带寄存器！

---

### 优化点 6：【S2 乘法 Bank 组合面积优化】消除 `dp_mantissa_bank.v` 中 T/FP16 重构的冗余 22-bit 加法器

- **代码位置**：[dp_mantissa_bank.v:150-152](file:///home/songxy/workspace/DP-Puzzel/src/verilog/lane/dp_mantissa_bank.v#L150-L152)。
- **当前 RTL 问题**：
  在 `dp_mantissa_bank.v` 中，TF32 / FP16 的 11×11 乘积由 4 个部分积相加重构：
  ```verilog
  ((hh_extended << (2 * `DP_MUL_LO)) + ((hl_extended + lh_extended) << `DP_MUL_LO) + ll_extended)
  ```
  这里写了**三个加法号**（`hl + lh`、`+ (hh << 8)`、`+ ll`）。但注意到 `ll` 是 4×4 无符号乘积，仅占 `[7:0]` 共 8 位；而 `hh << 8` 位于 `[21:8]`，两者的非零位域**完全正交、毫无重叠**！
- **优化方案**：
  - 将 `(hh_extended << 8) + ll_extended` 直接替换为零硬件代价的**位拼接 `{hh[`DP_PRODUCT_W-2*`DP_MUL_LO-1:0], ll}`**，然后仅与 `((hl + lh) << 4)` 做**一次加法**：
    ```verilog
    {hh[`DP_PRODUCT_W-2*`DP_MUL_LO-1:0], ll} + (({1'b0, hl} + {1'b0, lh}) << `DP_MUL_LO)
    ```
  - **预期收益**：每个乘法 Bank 省去 1 个加法器级（单 DP 共 8 Lanes × 2 Banks = **16 个 Bank**），既减小了占总面积 24.15% 的乘法器 Bank 面积，又缩短了 S1 $\rightarrow$ S2（当前 slack `+0.0039 ps`）在 TF32/FP16 下的关键路径延迟。

---

## 5. 优化优先级与对扩展配比（Mixed / Low-P 顶层）的辐射收益汇总

| 优先级 | 优化项 | 作用流水级 | 主要收益维度 | 是否改变外部接口 / 流水级 | 对其他混合配比（E96/128/192/256, Q64, QE128/192/256）的复用性 |
| :---: | :--- | :---: | :--- | :---: | :--- |
| **P0** | **优化点 1**：S6 二补码取负 `+1` 折叠进 S7 CSA | S6 $\rightarrow$ S7 | **Timing (S6) + Area + Power** | 否（纯内部等价代数变换） | **100% 复用**（所有顶层共享 `dp_global_align` / `dp_mixed_global_align`） |
| **P0** | **优化点 3**：S5 双路并行求和 + 旁路 LZD 与 14×8 Scale 乘法/窄 LZD 解耦 | S4 $\rightarrow$ S5 | **Timing (S5 全局最差路径)** | 否（Cycle-Accurate & Bit-Exact） | **100% 复用**（`dp_group` 与 `dp_group_qe` 均受益） |
| **P1** | **优化点 5**：S4 SOP 低 17b、S5 幅值低 9/17b、S1–S4 Scale 旁带细粒度门控 | S1 $\rightarrow$ S5 | **Dynamic Power (大幅降低 E/H/Q 无效翻转)** | 否（读端按同拍类型掩码恢复 0） | **100% 复用**（4 个基础组及 QE 扩展组直接受益） |
| **P1** | **优化点 2**：S6 `dp_bidir_shift` 正反向移位量并行减法 | S6 | **Timing (S6 移位控制端)** | 否（Bit-Exact） | **100% 复用**（所有顶层共用 `dp_bidir_shift`） |
| **P2** | **优化点 4**：S8 `dp_fp32_round` 位宽收紧（32b$\rightarrow$11b）与 Guard/Sticky 提取简化 | S8 | **Timing (S8) + Area** | 否（Bit-Exact） | **100% 复用**（所有顶层共用 `dp_fp32_round`） |
| **P2** | **优化点 6**：S2 `dp_mantissa_bank` `{hh, ll}` 拼接替代加法器 | S2 | **Timing (S2) + Area** | 否（Bit-Exact） | **100% 复用**（所有含基础组的顶层共用 `dp_mantissa_bank`） |
