> 功能：定义 dp_top v2.0 面向面积/功耗/时序协同优化的端到端 S1–S8 微架构合同与接口演进规范；范围：基础 T8H16Q32E64（可扩展 GROUPS=1..14）及统一解包/Lane/Group/Backend 体系；版本：v2.0；修改时间：2026-12-02 01:38:00 +08:00；对应代码：[dp_defs.vh](../../../verilog/parameter/dp_defs.vh)、[dp_top.v](../../../verilog/top/dp_top.v)、[dp_c_unpack.v](../../../verilog/unpack/dp_c_unpack.v)、[dp_global_align.v](../../../verilog/top/common/dp_global_align.v)、[dp_bidir_shift.v](../../../verilog/arithmetic/dp_bidir_shift.v)、[dp_final_csa_sum.v](../../../verilog/arithmetic/dp_final_csa_sum.v)、[dp_fp32_round.v](../../../verilog/arithmetic/dp_fp32_round.v)、[dp_group.v](../../../verilog/group/dp_group.v)、[dp_scale_unpack.v](../../../verilog/unpack/dp_scale_unpack.v)、[dp_lzd.v](../../../verilog/arithmetic/dp_lzd.v)、[dp_lane.v](../../../verilog/lane/dp_lane.v)、[dp_lane_unpack.v](../../../verilog/unpack/dp_lane_unpack.v)、[dp_mul_unit.v](../../../verilog/lane/dp_mul_unit.v)、[dp_mantissa_bank.v](../../../verilog/lane/dp_mantissa_bank.v)、[dp_exponent_bank.v](../../../verilog/lane/dp_exponent_bank.v)、[dp_lane_align.v](../../../verilog/lane/dp_lane_align.v)、[dp_rtz_shift.v](../../../verilog/arithmetic/dp_rtz_shift.v)。

# dp_top v2.0 微架构优化设计规范

本规范升级并取代 [v1.8 合同](dp-top-v1.8.md)。在保持 **L8 / II=1**、同步低有效 `rst_n`、逐拍无气泡切换 11 种格式以及相对 NVIDIA B200（`tcgen05` 融合 `A*B+C`）严格非劣精度（数值桶 `Worst-Bucket ΔHit@1ULP >= 0.0%`、`INT8` 零误差）的前提下，完成了 **S1–S8 全流水线（Lane + Group + Backend）** 的面积、功耗与时序协同重构，锁定 `LOCAL_W = 27` / `GLOBAL_W = 37`，并彻底清除历史兼容开关（`BASELINE_V18`、`E_FIXED_COORD`、`COMPACT_UNPACK`）与重复逻辑，同时为后续多 Group 算力配比拼接预留统一的参数化后端。

## 1. 对齐位宽合同（B200 等价精度实验锁定）

两阶段解耦扫描实验证据见 [shift_width 位宽选择报告](../../../../lab/shift_width/width_select.md)：

| 对齐级 | 默认位宽（v2.0） | 定点小数位 | 精度结论 |
| --- | --- | --- | --- |
| **S3 局部右移器（`LOCAL_W`）** | **27 bit**（`LEAF_W = 28`） | `P = 25`（Non-FP4） | 相对 256-bit MPFR golden 与 B200 严格非劣下界（65/65 桶 PASS，`min ΔHit@1ULP = +0.00%`）；26 bit 回退 `-1.23%` |
| **S6 全局移位器（`GLOBAL_W - 1`）** | **36 bit**（`GLOBAL_W = 37`，`SUM_W = 40` @ `N=5`） | `F = 35`（Float）；`INT_GLOBAL_F = 4`（INT8） | 固定 `LOCAL_W = 27` 下全 11 格式严格非劣下界（`min ΔHit@1ULP = +0.00%`） |

> 默认参数已全部收口至 [dp_defs.vh](../../../verilog/parameter/dp_defs.vh)：`DP_DEFAULT_LOCAL_W = 27`（`DP_MIN_LOCAL_W = 24`）、`DP_DEFAULT_GLOBAL_W = 37`。`dp_top` 已放宽 `GROUPS = K_FP16 / 4` 支持 `1..14`（`K_FP16 = 4..56`）。

## 2. S1–S8 全流水微架构总览

| 级 | v2.0 微架构实现 | 状态 |
| --- | --- | --- |
| **S1** | 统一 **“3 纯组合解码积木 + 3 顶层”** 解包体系；S1 前 A/B 符号/active/特殊值预配对（仅 17 FF 旁带，移除死 `active[7:4]`）；同使能 A/B 位段打包 `dp_lib_DFFE` + 3 段尾数/指数/特殊值精细门控 | 已实现 |
| **S2** | 抽离可复用四乘法器组 `dp_mul_unit`（`HH 8×8, HL 8×4, LH 4×8, LL 4×4`）；零重叠拼接 + 共享 12b 加法器 + 18b 加法器；`dp_exponent_bank` 专注 T/H/Q（30b 输出），HiF4 `e2` 改为 2 门半加器旁路；Lane MAX 树 `N=8→4`；紧凑 S2 寄存器（106b 乘积 + 30b 指数 + 2b HiF4 + 30b 旁带）与全格式门控 | 已实现 |
| **S3** | 消除动态左移器；`dp_rtz_shift` 支持窄输入 `IN_W` 静态裁零（Slot 0/1 `22b/9b`，Slot 2/3 `8b/6b`）；FP4 两两求和 4→1 融合为单 10b `±a ± b` 加法器；Float/INT8 改纯 1 级 XOR 反码并导出 3b `out_cin_sum`（消除全部 32×28b 增一器）；S3 叶子按活跃度 + 3 段门控 | 已实现 |
| **S4** | 扁平 `dp_csa_4to2 + dp_csa_3to2`（零进位链汇入 3b `cin_term`，Float 放 `[2:0]`、INT8 放 `[14:12]`）+ 唯一 30b CPA；统一 2-bit 常量拼接左移 MUX（0/1/2 位）；`out_sop` 门控 E 低 16b 与 INT8 低 12b | 已实现 |
| **S5** | **Group**：31b 组和与 abs；`dp_scale_unpack` 共享单 8b 减法器；仅 NVFP4/HiF4 使能 4×4 & 14×8 scale 乘法及系数寄存器；10b `msb_exp`；4-bit LUT + 2^K 分治无加法器 `dp_lzd`；移除冗余 `out_z` 减法器。<br>**C 通道**：移除 INT32 双重 32b 取反，INT32 直接补码旁路至 `r5_c_int`；FP32 仅存 24b 有效尾数 `r5_c_mag24`（省 8 个恒零 FF），FP32/INT32 互斥门控 | 已实现 |
| **S6** | 36-bit 全局对齐（`N = GROUPS + 1`）；**C 通道特化为单向 24-bit `dp_rtz_shift`**（省 1 套双向反转 MUX 与 `-in_net`）；Group 路径保留 36b `dp_bidir_shift`；**延迟 `+1` 反码**（1 级 XOR 替代 `N` 路 37b 补码增一器，导出 `CIN_W`-bit `out_cin_sum`）；FP32 元数据在 INT8 下整体门控 | 已实现 |
| **S7** | 可扩展平衡 CSA 树 `dp_final_csa_sum`（支持任意 `N = 2..15`、总操作数 `2..16`）；`N=5, USE_CIN=1`（6 操作数）采用并行 `3:2 + 3:2 -> 4:2 -> 唯一 40b CPA`，吸收 `r6_cin_sum` 且保持 5-XOR 深度不变；`r7_sum[3:0]` 与 FP32 元数据在 INT8 下门控 | 已实现 |
| **S8** | `dp_fp32_round` 彻底重构：全路径收窄至 11-bit 有符号指数运算（消除全部 32-bit 算术）；单向 40-bit 左移归一化与指数并行；Normal 零比较器直接切 `{sig24, G, S}`，Subnormal 走紧凑 5 级 26-bit Sticky 右移桶；**25-bit 统一 RNE 增量器**替代 44-bit 舍入加法器与 40×32b 比较器；INT8 模式下对 `dp_fp32_round` 全输入钳零隔离 | 已实现 |

## 3. S1 统一解包架构（3 组合积木 + 3 顶层）

为消除 All / QE / Q-only / E-only 四套解包间的代码复制与端口膨胀，v2.0 采用 **单一真值源（Single Source of Truth）两层解包**：

1. **纯组合解码积木（0 寄存器）**：
   - `dp_decode_q_byte.v`：单 byte MXFP8/6 解码（高 6 位对齐 `[7:2]`），共享 1 个 5-bit re-bias 加法器统一至 `bias = 15`，供 All / QE / Q 三者共用。
   - `dp_decode_e_nibble.v`：单 nibble MXFP4/NVFP4/HiF4 解码（合并 E2M1 LUT + HiF4 `e1` 移位），供 All / QE / E 三者共用。
   - `dp_decode_th_int.v`：半 lane TF32/FP16/BF16/INT8 解码，仅全精度 `dp_lane_unpack(QE_ONLY=0)` 例化。
2. **统一 S1 顶层（完整拥有预配对与同使能打包 `dp_lib_DFFE`）**：
   - `dp_lane_unpack.v`：All 与 QE 合一（`QE_ONLY = 0/1` 静态裁剪 T/H/INT8 与门控分支），输出 `out_product_active` 缩为 4-bit。
   - `dp_lane_unpack_q.v`：Q-only 专用（M16/E20/4-slot，3 组打包 DFFE，85 FF/lane）。
   - `dp_lane_unpack_e.v`：E-only 专用（M32/8-slot，S1 前完成 `a_sign ^ b_sign` 与 2b `shift`，2 组打包 DFFE，74 FF/lane）。
3. **寄存器与打拍规范**：
   - 保持显式 DFF 原语（`dp_lib_DFFRU` 控制同步复位、`dp_lib_DFFE` 数据通路无复位带使能）；
   - 吸收 Vortex 级间打包思路：**同流水边界 + 同使能**字段打包进单个 `dp_lib_DFFE`，**仅在时钟门控使能不同时**拆分 DFFE，兼顾可读性、ICG 共享率与多精度功耗门控。

## 4. S2 专用乘法器组、指数加法与 MAX 树

- **可复用乘法器组 `dp_mul_unit.v`**：每 lane 例化 2 组（Bank 0 / Bank 1），每组固定 `{HH 8×8, HL 8×4, LH 4×8, LL 4×4}`：
  - **11×11（TF32/FP16）**：高 7b + 低 4b 分块，`HH<<8` 与 `LL` 零重叠直接拼接，`HL + LH` 进共享 12b 加法器，再与 `{HH[13:0], LL[7:4]}` 进 18b 加法器，低 4 位直拼 `LL[3:0]`。
  - **8×8（BF16 / INT8）**：BF16 与 INT8 偶数路直走 `HH`；INT8 奇数路拆为 `HL (A×B_L)` + `LH (B_H×A)`，复用同一 12b 加法器算 `{4'd0, HL[11:4]} + LH`，低 4 位直拼 `HL[3:0]`。
  - **4×4（Q / E）**：Q 仅启最小的 `LL` + `LH` 并隔离 `HH/HL`；E 四路全拆独立输出。
  - 单 bank 重组加法器总宽从 `4×22b = 88b` 降至 **`30b`（-66%）**；`dp_mantissa_bank` 输出紧凑零废位 **`106b`**，输出路由 MUX 从 `176b` 三选一缩至 `31b` 二选一。
- **指数加法与 4 路 MAX**：`dp_exponent_bank` 专注 T/H/Q（`30b`），HiF4 `e2` 改为 `dp_lane` 内 2 门半加器；`u_lane_exponent_max` 由 `N=8` 缩为 **`N=4`**（比较器 7→3，-57%），屏蔽 `INT8`。

## 5. S3 专用移位器、FP4 融合与 S4–S5 累加/缩放

- **S3 专用移位与融合（[dp_lane_align.v](../../../verilog/lane/dp_lane_align.v) + [dp_rtz_shift.v](../../../verilog/arithmetic/dp_rtz_shift.v)）**：
  - 移除前端可变左移器；Slot 0/1 采用 `IN_W=22, SHIFT_W=9`，Slot 2/3 缩为 `IN_W=8, SHIFT_W=6`（低 19 位静态裁零）。
  - FP4 两两求和融合为单 10b 加法器 `a_inv + b_inv + {neg_a & neg_b, neg_a ^ neg_b}`。
  - Float/INT8 改纯 1 级 XOR 反码并导出 3-bit `out_cin_sum`，消除全部 4×28b 补码增一器。
- **S4 CSA 与移位（[dp_lane.v](../../../verilog/lane/dp_lane.v)）**：
  - 扁平 `dp_csa_4to2 + dp_csa_3to2` 汇入 `cin_term`（Float 放 `[2:0]`、INT8 放 `[14:12]`）+ 唯一 30b CPA；统一 2-bit 常量拼接左移 MUX（0/1/2 位）。
- **S5 Group（[dp_group.v](../../../verilog/group/dp_group.v) + [dp_scale_unpack.v](../../../verilog/unpack/dp_scale_unpack.v) + [dp_lzd.v](../../../verilog/arithmetic/dp_lzd.v)）**：
  - `dp_scale_unpack` 共享单个 8-bit 无偏减法器（`-127 / -48 / -7`）；`scale_mag` / 4×4 / 14×8 系数乘法及寄存器仅对 `NVFP4/HiF4` 使能；10-bit `msb_exp`；4-bit LUT + 2^K 分治无加法器 `dp_lzd`；移除死 `out_z` 减法器。

## 6. S5(C)–S8 后端微架构优化

### 6.1 Stage 5 C 通道解包与 INT32 直接旁路（[dp_c_unpack.v](../../../verilog/unpack/dp_c_unpack.v)、[dp_top.v](../../../verilog/top/dp_top.v)）
- **消除 INT32 64-bit 双重取反**：旧实现在 `dp_c_unpack` 用 `-in_data` 将 INT32 补码转原码，S5 寄存后又在 `dp_top` 用 `-c_magnitude_q` 转回补码。v2.0 彻底删除两级 32-bit 补码器，INT32 直接由 `r4_c_raw` 寄存到专用 `r5_c_int[31:0]`（使能 `r5_c_int_en = rst_n & r4_valid & r4_is_int8`）。
- **FP32 尾数瘦身与互斥门控**：FP32 C 仅寄存高 24-bit `{hidden, frac23}` 至 `r5_c_mag24`（省去 8 个恒零 FF），与符号/指数/特殊值打包进 `ff_s4_s5_c_fp_meta`（使能 `r5_c_fp_en = rst_n & r4_valid & ~r4_is_int8`），同时清除 `c_z_d`/`c_z_q`/`source_z` 死连线。

### 6.2 Stage 6 全局对齐、C 单向右移与延迟 `+1` 反码（[dp_global_align.v](../../../verilog/top/common/dp_global_align.v)）
- **C 通道（Source `N-1`）单向右移特化**：在 `PRECOMPUTED_EXPONENT=1` 下，C 不做 LZD（`c_z = 0`），其 `compare_exp[C] == raw_anchor[C]`，故 `E_max >= raw_anchor[C]` 恒成立，C 永远只右移。S6 对 C 例化单向 `dp_rtz_shift #(.W(36), .IN_W(24))`，直接消费 24-bit 有效尾数，消除 1 套 36-bit 双向位反转 MUX、11-bit 取反器与底 12-bit 移位输入。
- **延迟 `+1` 反码（`DELAYED_NEGATE=1`）**：将 S6 移位后的 `N` 路 37-bit 串行补码器改为 1 级 XOR 按位取反，并输出 `CIN_W = $clog2(N + 1)` 位的延迟进位计数 `out_cin_sum`（INT8 模式下 Group 仍走反码 `+1`，而补码直通的 INT32 C 令 `neg_cin[N-1] = 0`）。S6 关键路径彻底移除整条 37-bit 进位链。
- **元数据门控**：`{r6_common, r6_negative_zero, r6_special}` 按 `rst_n & r5_valid & ~r5_is_int8` 打包门控。

### 6.3 Stage 7 可扩展 CSA 累加树（[dp_final_csa_sum.v](../../../verilog/arithmetic/dp_final_csa_sum.v)）
- **任意组数可扩展压缩树**：摆脱旧版 `N=2/3/5` 硬编码，支持任意 `N = 2..15`（加 `in_cin_sum` 后总操作数 `OPERANDS = 2..16`），自动生成最优深度 `3:2 / 4:2` 压缩树 + 唯一 `SUM_W`-bit CPA。
- **零额外深度吸收 `cin_sum`**：对默认 `dp_top`（`N=5, USE_CIN=1 -> 6` 操作数），使用并行 `3:2(0..2)` + `3:2(3..5)` → `4:2` → `40b CPA`，压缩深度维持 5-XOR 不变（与原 5 输入树相同），且 `in_cin_sum` 高 `SUM_W - CIN_W` 位为编译期常量 `0`，综合器自动将高位 `3:2` 化简为半加器。
- **INT8 精细门控**：`r7_sum[INT_GLOBAL_F-1:0]`（低 4-bit 在 INT8 下恒零）与 `{r7_common, r7_negative_zero, r7_special}` 均在 INT8 模式关闭时钟。

### 6.4 Stage 8 FP32 规格化、RNE 舍入与输出打包（[dp_fp32_round.v](../../../verilog/arithmetic/dp_fp32_round.v)）
- **全窄位宽运算**：移除全部 `signed [31:0]` 指数/移位变量，统一收窄至 `EXP_CALC_W = 11` 位；无偏指数化简为单步 `in_anchor + (SUM_W - GLOBAL_MAG_W) - leading`。
- **单左移归一化 + 零比较器 Sticky + 26-bit 次正规右移**：
  1. `dp_lzd` 后执行一次单向 `SUM_W`-bit（40b）左移 `norm_magnitude = magnitude << leading`，与指数判决并行；
  2. Normal 路径直接常量切位取 26-bit `{norm_sig24, norm_guard, |norm_sticky}`，**零二次移位、零任何比较器**；
  3. Subnormal 路径（`exp < -126`）仅对 26-bit 窗口做 5 级（`1/2/4/8/16`）带 Sticky 聚类的右移桶（`sub_shift >= 25` 饱和，临界 `exp = -150` 仍精确保留 half-ULP Guard 与 Sticky）；
  4. 统一 **25-bit RNE 增量器**（替代旧 44-bit 舍入加法器），同步覆盖 Normal 进位归一化、Subnormal 满进位升最小 Normal 及溢出钳位 `Inf`。
- **INT8 操作数隔离**：`dp_top` 在 `r7_is_int8 == 1` 时将送入 `u_fp32_output` 的 `in_sum`、`in_anchor`、`in_negative_zero` 全量钳零，杜绝 INT8 流量驱动 S8 LZD 与桶移位器动态翻转。

## 7. DP 顶层接口优化分析与 Vortex FEDP 对照规划

对照开源 RISC-V GPU **Vortex TCU / FEDP**（`VX_tcu_fedp_*`，支持多精度融合点积、统一 `fmt_s / fmt_d`、`a_row / b_col / c_val / d_val` 与流水 `enable`）及本项目 **16×4 TensorCore（4×4 广播组）** 目标，对 `dp_top` 当前接口与参数提出如下评估与后续演进建议（当前 v2.0 保持既有端口兼容以复用验证体系，以下变更项作为 v2.1 阵列接入与混合配比统一顶层的明确输入）：

| 维度 | Vortex FEDP 典型设计 | 当前 `dp_top` v2.0 接口 | 优化评估与建议 |
| --- | --- | --- | --- |
| **流控 / 背压** | 管线级全局 `enable`（反压停顿）或 `valid/ready` 封装 | 三源原子组合握手（`in_*_valid` / `out_*_ready`），输出无背压（`L=8, II=1`） | **保持 DP 核内无背压**（避免 `out_ready` 扇出至 64 DP × 8 级 FF 恶化时序，背压由 DP-Group 出口 Skid/FIFO 或信用流控处理）。<br>**建议优化**：阵列集成版核可精简掉 Mealy 组合 `out_*_ready` 环与冗余三路 valid，收敛为单 `in_valid`（三源对齐与合法性检查上移至 DP-Group 边界）。 |
| **输入格式 (`fmt_s`)** | 统一 `fmt_s`（或扩展异构 A/B 格式） | 独立 `in_a_datatype[3:0]`、`in_b_datatype[3:0]` + `in_scale_*_datatype[1:0]` | **保留 `in_a_datatype` 与 `in_b_datatype` 独立端口**，为后续异构混精度（如 `W4A8` / `W4A16` 权重量化）预留零改动接口；单 DP 内 `scale_datatype` 可保留以支持同格式多 scale（如 FP4 配 E8M0/E4M3）。 |
| **累加/输出格式 (`fmt_d`)** | 独立 `fmt_d`（支持 FP32 / FP16 / BF16 / INT32） | 1-bit `in_c_datatype` / `out_d_datatype`（仅 FP32 / INT32） | **建议 v2.1 扩至 2-bit**（`00=FP32, 01=INT32, 10=FP16, 11=BF16`），在 S8 增加轻量 FP16/BF16 RNE 截断打包分支即可原生覆盖大模型推理低精度输出。 |
| **随路元数据 (`tag`)** | 透传 `tag` 携带 warp/reg ID | 1-bit `in_last` / `out_last` | **不在单 DP 内复制宽 `tag`**（固定延迟 `L=8` 阵列可在 DP-Group 级共用 1 份 8 拍元数据移位链，省 64× FF）；单 DP 保留 `in_last/out_last`（或可选参数 `TAG_W`，默认 1）。 |
| **舍入模式与异常 (`frm`/`fflags`)** | 部分 FP 单元提供 3b `frm` 与 5b `fflags` | 固定 RNE，无 `fflags` 端口 | **维持固定 RNE、不增 `frm`/`fflags`**，与 NVIDIA tcgen05 / Ascend Cube 定位一致，避免增加 S8 舍入面积与无用异常连线。 |
| **结构化稀疏 (2:4)** | 前端 `VX_tcu_sp_mux` 在进入 `fedp` 前完成筛选 | 稠密向量输入 | **维持核心稠密输入**；若后续支持 2:4 稀疏，选择 MUX 放在 L0 → DP-Group 广播入口，不侵入 `dp_top`。 |
| **算力配比与裁剪参数** | 通过 `N` / `LATENCY` / `VX_config` 裁剪构型 | `K_FP16`（现已支持 `GROUPS=1..14`）、`LOCAL_W=27`、`GLOBAL_W=37` | **建议在下一步统一混合顶层时新增组合参数**：<br>• `NUM_BASE_GROUPS` / `NUM_QE_GROUPS` / `NUM_Q_GROUPS` / `NUM_E_GROUPS`：依托已参数化的 `dp_global_align`（任意 `N`）与 `dp_final_csa_sum`（`N=2..15`），单套顶层即可零重复拼装 `T8H16Q32E64 / E96 / E128 / Q64E128 / Q64E64 / Q32E64 / E64` 等任意算力配比；<br>• `ENABLE_INT8`（默认 1）：纯浮点 DP/DSE 扫描时一键裁剪 INT8 乘加、`r5_c_int` 与 S8 整数支路。 |

## 8. 相邻主要版本对照与全量验证回执

- `v1.8/v1.9 → v2.0`：~~默认 LOCAL_W=28/GLOBAL_W=40；多套重复解包与 88b 乘法重组加法器；176b/72b 冗余 S2 寄存；8 路 Lane MAX；4 路全宽 S3 移位+可变左移；S3 4×28b 增一器与 4×10b FP4 加减器；S4 3-CPA 树；S5 冗余 `out_z` 减法器与 INT32 64-bit 双重取反；S6 C 双向大移位器与 5×37b 串行补码器；S7 仅支持 `N=2/3/5` 的固定 CSA；S8 32-bit 算术 + 双 44b 双向移位器 + 40×32b 比较器 + 44b 舍入加法器；历史 `BASELINE_V18`/`E_FIXED_COORD`/`COMPACT_UNPACK` 开关~~ → 锁定 `LOCAL_W=27`、`GLOBAL_W=37`；3 积木 + 3 顶层统一解包；`dp_mul_unit` 30b 重组与 106b/30b 零废位 S2 寄存；4 路 Lane MAX；专用 S3 移位器、单 10b FP4 融合加减器与 S3→S4 CSA 延迟 `+1` 单 CPA；无加法器 4-bit LUT 分治 `dp_lzd`；S5 INT32 直接补码旁路与 24b FP32 C 寄存；S6 单向 24b C 右移 + 延迟 `+1` 反码；S7 可扩展 `N=2..15` 平衡 CSA 树（6 操作数保持 5-XOR 深度）；S8 11-bit 指数 + 单 40b 左移 + 26b Sticky 次正规右移 + 25b RNE 增量器与 INT8 操作数隔离。
- **全量精度与 Lint 验收（2026-12-02，`backend_v2_L27_G37`，export `DP_verilog_3b489d1f9f289b52`）**：
  - **Verilator 5.050 Lint**：`dp_top` 在 `K16(4G)`、`K24(6G)`、`K32(8G)`、`K48(12G)` 全部通过 `-Wall -Wno-UNUSEDSIGNAL -Wno-DECLFILENAME`（0 error / 0 warning）；兄弟顶层 `dp_top_e`、`dp_top_q32e64`、`dp_top_t8h16q32e96` 兼容通过。
  - **全量 11 格式 308,500 用例精度回归**（报告：[eval_vs_b200.md](../../../../test/runs/dp_top_eval/backend_v2_L27_G37/eval_vs_b200.md)）：
    - **11 / 11 格式输出 `dut_out.bin` 与优化前 `L27_G37` 基线（`group_v2_L27_G37`）100% SHA-256 bit-exact**；
    - **`INT8 + INT32`**：22,500 / 22,500 **0 mismatch**；
    - **vs NVIDIA B200**：82/83 PASS（全部 65 个数值桶 + 整数桶 PASS，`min ΔHit@1ULP = +0.00%`；唯一非 PASS 为既定基线 `mxfp4_e2m1/infinities = 99.60%`）。
  - **后续步骤**：待确认是否推进混合顶层统一参数化后，再执行 N12 DC 综合与真实负载功耗重测。
