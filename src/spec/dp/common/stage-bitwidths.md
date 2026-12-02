> 功能：定义 S1–S8 逐级定点格式、LOCAL_W=27 / GLOBAL_W=37 位宽推导与精度定标依据；范围：DP 全数据通路定点坐标体系；版本：v2.0；修改时间：2026-12-02 10:05:00 +08:00；对应代码：[dp_defs.vh](../../../verilog/parameter/dp_defs.vh)、[dp_functions.vh](../../../verilog/parameter/dp_functions.vh)、[dp_lane.v](../../../verilog/lane/dp_lane.v)、[dp_group.v](../../../verilog/group/dp_group.v)、[dp_top.v](../../../verilog/top/dp_top.v)。

# 逐级定点位宽与精度窗口推导（Stage Bitwidths & Precision Windows）

## 1. 核心参数锁定（v2.0）

| 参数 | v2.0 默认值 | 下界约束 | 作用 |
|---|---:|---|---|
| `LOCAL_W` | **27** | `>= 24`（`DP_MIN_LOCAL_W`） | S3 局部对齐无符号移位窗口宽度（含 `I=2` 整数位 + `P = LOCAL_W - 2 = 25` 小数位） |
| `GLOBAL_W` | **37** | `>= max(LOCAL_W + 4, 29)` | S6 全局对齐叶子有符号宽度（36-bit 无符号移位 `GLOBAL_MAG_W = 36` + 1-bit 符号位） |
| `MAG_W`（Group S5） | **30** | `LOCAL_W + 3` | Group 层 S5 输出无符号幅值位宽（所有四类 Group 完全一致） |
| `ANCHOR_W` | **10** | `anchor_width(GLOBAL_MAG_W)` | 10-bit 有符号容器 MSB 指数与 LZD 归一化比较指数位宽（覆盖范围 `[-512, +511]`） |
| `SUM_W`（Top S7） | `GLOBAL_W + clog2(N)` | `40`（4G）~ `42`（16G） | S7 CSA+CPA 最终有符号和位宽（`N = TOTAL_GROUPS + 1`） |

> **精度定标依据**：在 `test/testdata_arch/data/dataset_v1`（308,500 笔，覆盖 11 种格式与 Qwen3-8B / `cancel` / `swamping` / `wide_scale`）上与 NVIDIA B200 实测和 256-bit MPFR 参考对比扫描后锁定 **`(LOCAL_W=27, GLOBAL_W=37)`**——较旧版 `(28, 40)` 进一步压缩了 S3/S6 桶形移位器、S6 叶子寄存器和 S7 CSA/CPA 宽度，同时保持与 B200 精度齐平（`min_Δ1ULP = +0.00%`）。

## 2. 逐级定点格式表（`P = LOCAL_W - 2 = 25`, `GLOBAL_MAG_W = 36`）

记 `S` 为符号位、`I` 为整数位、`F` 为小数位（补码 Two's Complement 记为 `TC`，原码 Sign-Magnitude 记为 `SM`）。

### 2.1 Lane 层（S2 乘积 → S3 对齐叶子 → S4 Lane SOP）

| 格式 | S2 无符号乘积 | S3 叶子 (`LEAF_W=28`, TC) | S4 Lane SOP (`LANE_SOP_W=30`, TC) | 备注 |
|---|---|---|---|---|
| **TF32** | `U22 (I2 F20)` | `S1 I2 F25` | `S1 I2 F27` | 2-bit 统一坐标左移对齐 |
| **FP16 / BF16** | `U22 (I2 F20)` / `U16` | `S1 I2 F25` | `S1 I3 F26` | 1-bit 坐标对齐 |
| **MXFP8 / MXFP6** | `U8 (I2 F6)` | `S1 I2 F25` | `S1 I4 F25` | 4 元素自然增长 2-bit |
| **MXFP4 / NVFP4** | `U8 (I6 F2)` | `S1 I9 F18`（高位 12b 有效） | `S1 I9 F20`（高位 14b 有效） | **旁路 S3 宽移位器**，低位硬接 0 |
| **HiF4** | `U8 (I4 F4)` | `S1 I7 F20`（高位 12b 有效） | `S1 I9 F20`（高位 14b，含 `e2` 融合） | S4 树后以 3-way 常量拼接消耗 `e2` |
| **INT8** | `S16 (I15)` | `S1 I15 F12`（高位 16b 有效） | `S1 I17 F12`（高位 18b 有效） | **旁路 S3 宽移位器**，低位硬接 0 |

### 2.2 Group 层（S5 无符号幅值与坐标，四类 Group 统一出口）

所有四类 Group（`dp_group` / `dp_group_qe` / `dp_group_q` / `dp_group_e`）在 S5 均输出统一的 **`MAG_W = 30` 位无符号幅值**与 **10-bit 有符号 `out_anchor` / `out_compare_exp`**：

| 格式 | S5 `out_magnitude` (`MAG_W=30`, SM) | 有效高位宽 | `COORD_OFFSET`（与 `LOCAL_W` 无关常量） |
|---|---|---|---|
| **TF32** | `U30 (I3 F27)` | 30 bit | `-252` |
| **FP16** | `U30 (I4 F26)` | 30 bit | `-27` |
| **BF16** | `U30 (I4 F26)` | 30 bit | `-251` |
| **MXFP8 / MXFP6** | `U30 (I5 F25)` | 30 bit | `-26` |
| **MXFP4** | `U30 (I10 F20)` | **14 bit**（低 16b 门控/清零） | `+9` |
| **NVFP4 / HiF4** | `U30 (I12 F18)` | **22 bit**（14×8 乘法结果，低 8b 门控/清零） | `+11` |
| **INT8** | `U30 (I18 F12)` | **18 bit**（高 18b 有效） | N/A（整数旁路） |

> **关键设计：分段精度门控（Segmented Precision Gating）**：在 S5 `out_magnitude` 的 30 个触发器上按 `[29:16]`（14b）、`[15:8]`（8b）、`[7:0]`（8b）分段使能——跑 MXFP4 时仅翻转高 14 FF；跑 NVFP4/HiF4 时仅翻转高 22 FF，低 8 位在读侧/专用 `dp_group_e` 中直接硬接 `0`，显著降低低精度动态功耗。

### 2.3 DP-Top 后端（S6 全局对齐 → S7 CSA/CPA → S8 FP32/INT32 输出）

| 阶段 | 浮点路径（FP32 输出） | 整数路径（INT32 输出） |
|---|---|---|
| **S6 输入幅值** | Group `U30` 零扩展至 `U36`；`C` 为 `24b` 左对齐至 `U36[35:12]` | Group `U18` 对齐整数位；`C` 32-bit 原码/补码直接旁路 |
| **S6 对齐叶子** | `GLOBAL_W = 37`（`S1 I1 F35`，**反码 Ones' Complement** + `out_cin_sum`） | `S1 I32 F4`（`INT_GLOBAL_F = 4`，`C` 直接移位注入） |
| **S7 最终和 `SUM_W`** | `S1 I(1+clog2(N)) F35`（4G 为 40b；8G 为 41b；16G 为 42b） | `S1 I(32+clog2(N)) F4`（截断取 `[INT_GLOBAL_F +: 32]` 得精确 INT32） |
| **S8 输出 `out_d`** | 40~42b 单向左移规格化 → 26b `{sig24, G, S}` → 25b RNE → **FP32 (32b)** | S7 结果经 1 级寄存直接输出 **INT32 (32b)** |

## 3. 容器坐标与双向移位原理解释

Group 在 S3 预计算 **容器 MSB 指数（Container MSB Exponent）** `out_anchor`：
$$\text{out\_anchor} = E_{\text{group\_max}} + E_{\text{scale\_a}} + E_{\text{scale\_b}} + \text{COORD\_OFFSET}$$
该值表示 `out_magnitude[MAG_W-1]` 对应的真实 2 的幂次权重。由于未做规格化移位，`out_magnitude` 高位可能存在 $z$ 个前导零（由 S5 `dp_lzd` 检出），因此其真实最高有效 1 的指数为：
$$\text{out\_compare\_exp} = \text{out\_anchor} - z$$
S6 全局 `dp_max_tree` 跨全部活跃源选出 $E_{\max} = \max(\text{out\_compare\_exp})$。对每个 Group 源，净移位量为：
$$\Delta_{\text{net}} = \text{out\_anchor} - E_{\max}$$
- 若 $\Delta_{\text{net}} > 0$（该源存在前导零使 $\text{out\_anchor} > E_{\max}$）：**左移** $\Delta_{\text{net}}$ 位消除多余前导零；
- 若 $\Delta_{\text{net}} < 0$：**右移** $-\Delta_{\text{net}}$ 位向 $E_{\max}$ 对齐（RTZ 截断）。
- 对于累加源 **C**，由于 S5 解包已天然将 `sig24` 左对齐至 MSB（$z_C \equiv 0$），恒有 $E_{\max} \ge \text{anchor}_C$，因此 **C 永远只需单向 24-bit 右移**。
