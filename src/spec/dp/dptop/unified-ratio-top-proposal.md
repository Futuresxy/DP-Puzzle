> 功能：提出单一可配置参数化 `dp_top` 顶层设计方案（一套 RTL 生成全部算力配比）；范围：v2.1 候选设计方案（待评审确认后实施）；版本：v2.1-draft；修改时间：2026-12-02 02:28:00 +0800；对应代码：候选方案，依托已完成的 v2.0 [dp_group.v](../../../verilog/group/dp_group.v)、[dp_group_qe.v](../../../verilog/group/dp_group_qe.v)、[dp_group_q.v](../../../verilog/group/dp_group_q.v)、[dp_group_e.v](../../../verilog/group/dp_group_e.v)、[dp_global_align.v](../../../verilog/top/common/dp_global_align.v)、[dp_final_csa_sum.v](../../../verilog/arithmetic/dp_final_csa_sum.v)。

# 单一可配置参数化 `dp_top` 顶层架构方案（待评审）

## 1. 可行性结论：完全可行，且零性能/面积妥协

在 v2.0 完成以下两项基础统一后，**完全可以用唯一一份参数化 `dp_top.v` 替代原先分散维护的 11 个顶层文件**（`dp_top`、`dp_top_e`、`dp_top_e64`、`dp_top_q32e64`、`dp_top_t8h16q32e96/128/192/256`、`dp_top_t8h16q64e64/128`、`dp_top_t8h16q96e192`、`dp_top_t8h16q128e256` 及 `dp_top_mixed` / `dp_top_lowp` / `dp_mixed_global_align`）：

1. **四类 Group S5 输出接口已 1:1 统一**：`dp_group`、`dp_group_qe`、`dp_group_q`、`dp_group_e` 均为 **L=5 / II=1**，输出完全相同的 6 个端口 `{out_valid, out_negative, out_magnitude[MAG_W-1:0], out_anchor, out_compare_exp, out_special}`，且经 70,000 周期验证 100% bit-exact 等价。
2. **S6–S8 后端已高度参数化**：`dp_global_align` 已支持任意源数 `N`（含 C 单向 24b 右移与延迟 `+1` 反码），`dp_final_csa_sum` 已支持多源平衡 CSA（仅需补齐 `OPERANDS = 17..18` 即可完整覆盖至 16 组 `E256`），`dp_fp32_round` 天然按 `SUM_W` 参数化。

所有静态未例化的组数（`NUM_* == 0`）与 `ENABLE_INT8 == 0` 均通过 Verilog `generate if` 在编译/综合期彻底裁剪，**不产生任何冗余门或触发器**。

---

## 2. 顶层参数表与配比生成矩阵

### 2.1 建议参数接口

```verilog
module dp_top #(
  // 算力配比积木参数（四类 Group 自由组合，要求 TOTAL_GROUPS 在 1..16 之间）
  parameter integer NUM_BASE_GROUPS = 4,                    // 全精度 T2H4Q8E16 + INT8 组数
  parameter integer NUM_QE_GROUPS   = 0,                    // Q8E16 混合扩展组数
  parameter integer NUM_Q_GROUPS    = 0,                    // Q8 专用扩展组数
  parameter integer NUM_E_GROUPS    = 0,                    // E16 专用扩展组数

  // 功能裁剪与对齐窗口参数
  parameter integer ENABLE_INT8     = (NUM_BASE_GROUPS > 0) ? 1 : 0, // 0 静态裁除 INT8/INT32 通路
  parameter integer LOCAL_W         = `DP_DEFAULT_LOCAL_W,           // 默认 27
  parameter integer GLOBAL_W        = `DP_DEFAULT_GLOBAL_W,          // 默认 37

  // 派生端口宽度（由上述参数自动计算，调用方无需手填）
  parameter integer TOTAL_GROUPS    = NUM_BASE_GROUPS + NUM_QE_GROUPS + NUM_Q_GROUPS + NUM_E_GROUPS,
  parameter integer HIF4_GROUPS     = NUM_BASE_GROUPS + NUM_QE_GROUPS + NUM_E_GROUPS,
  parameter integer HIF4_E1_W       = (HIF4_GROUPS > 0) ? (HIF4_GROUPS * 4) : 1,
  parameter integer HIF4_E2_W       = (HIF4_GROUPS > 0) ? (HIF4_GROUPS * 2) : 1
) ( ... );
```

> 兼容性说明：对于外部脚本/综合工具，可保留薄壳包装（或直接通过 `-GNUM_BASE_GROUPS=... -GNUM_QE_GROUPS=...` 传参）例化任意配比，不再复制任何计算或流水代码。

### 2.2 一套顶层覆盖的全部算力配比示例

| 目标配比名称 | `NUM_BASE` | `NUM_QE` | `NUM_Q` | `NUM_E` | `ENABLE_INT8` | `TOTAL_GROUPS` | `N` (`+C`) | 支持格式 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `T8H16Q32E64`（默认） | 4 | 0 | 0 | 0 | 1 | 4 | 5 | 全部 11 种 |
| `E64`（纯 FP4） | 0 | 0 | 0 | 4 | 0 | 4 | 5 | 3 种 E |
| `Q32E64`（纯低精度） | 0 | 4 | 0 | 0 | 0 | 4 | 5 | 7 种 Q+E |
| `Q64`（纯 FP8/6） | 0 | 0 | 8 | 0 | 0 | 8 | 9 | 4 种 Q |
| `T8H16Q32E96` | 4 | 0 | 0 | 2 | 1 | 6 | 7 | 全部 11 种 |
| `T8H16Q32E128` | 4 | 0 | 0 | 4 | 1 | 8 | 9 | 全部 11 种 |
| `T8H16Q64E64` | 4 | 0 | 4 | 0 | 1 | 8 | 9 | 全部 11 种 |
| `T8H16Q64E128` | 4 | 4 | 0 | 0 | 1 | 8 | 9 | 全部 11 种 |
| `T8H16Q32E192` | 4 | 0 | 0 | 8 | 1 | 12 | 13 | 全部 11 种 |
| `T8H16Q32E256` | 4 | 0 | 0 | 12 | 1 | 16 | 17 | 全部 11 种 |
| `T8H16Q96E192` | 4 | 8 | 0 | 0 | 1 | 12 | 13 | 全部 11 种 |
| `T8H16Q128E256` | 4 | 12 | 0 | 0 | 1 | 16 | 17 | 全部 11 种 |
| 自定义（如 `T8H16Q48E160`） | 4 | 2 | 0 | 4 | 1 | 10 | 11 | 全部 11 种 |

---

## 3. 端口布局、合法性派生与参与掩码合同

### 3.1 确定性连续分组总线布局
按 **`BASE → QE → Q → E`** 固定顺序编号 `g ∈ [0, TOTAL_GROUPS-1]`：
- **`in_a` / `in_b`**：位宽 `TOTAL_GROUPS * 64`，第 `g` 组占 `[g*64 +: 64]`；
- **`in_scale_a` / `in_scale_b`**：位宽 `TOTAL_GROUPS * 8`，第 `g` 组占 `[g*8 +: 8]`；
- **`in_hif4_e1_a/b`（`HIF4_E1_W`）与 `in_hif4_e2_a/b`（`HIF4_E2_W`）**：仅按支持 HiF4 的组（`BASE → QE → E` 跳过 `Q` 组）紧凑排列；当 `HIF4_GROUPS == 0`（如纯 `Q64`）时自动钳位为 1-bit 哑端口（避免 Verilog-2005 负宽向量）。

### 3.2 编译期自动派生合法格式门控（`tuple_legal`）
无需手工改合法性判断，直接由四类组数与 `ENABLE_INT8` 编译期推导：
- `ALLOW_TH   = (NUM_BASE_GROUPS > 0)`（TF32 / FP16 / BF16）
- `ALLOW_INT8 = (NUM_BASE_GROUPS > 0) && (ENABLE_INT8 != 0)`（INT8 + INT32）
- `ALLOW_Q    = (NUM_BASE_GROUPS + NUM_QE_GROUPS + NUM_Q_GROUPS) > 0`（MXFP8 / MXFP6）
- `ALLOW_E    = (NUM_BASE_GROUPS + NUM_QE_GROUPS + NUM_E_GROUPS) > 0`（MXFP4 / NVFP4 / HiF4）

当 `ALLOW_INT8 == 0` 时，S5 `r5_c_int`、S6 `in_c_int` 旁路、S7 低位分片门控及 S8 整数选择 MUX 全部静态裁除。

### 3.3 分组参与掩码（防止闲置组污染并实现零功耗翻转）
在混合配比中（例如 `T8H16Q64E128` 运行 FP16 或 Q 请求时），并非所有组都参与本拍计算：
1. **S0 输入使能门控**：
   - `BASE` 组：`req_fire`
   - `QE` 组：`req_fire & (in_is_q | in_is_e)`
   - `Q` 组：`req_fire & in_is_q`
   - `E` 组：`req_fire & in_is_e`
   非参与组从 S0 起完全静默，内部 S1–S5 零翻转。
2. **S5 → S6 参与掩码（`in_source_active[N-1:0]`）**：
   顶层仅需沿 S1–S5 随路传递 **2-bit** 类别标志 `{r5_is_q, r5_is_e}`（C 源恒为 `1'b1`），即可在 S6 恢复每路 `source_participating[i]`，并送入 `dp_global_align` 完成四重隔离：
   - **MAX 树隔离**：`source_active[i] &= in_source_active[i]`；
   - **特殊值隔离**：`nan / invalid / pos_inf / neg_inf` 逐源与 `in_source_active[i]` 相与，杜绝闲置组残留特殊标志污染；
   - **全负零归约隔离**：非参与源在 `&negative_zero` 中贡献中性元 `1'b1`（`~in_source_active[i] | (in_negative[i] & (result_mag == 0))`）；
   - **叶子与反码进位隔离**：非参与源 `out_leaves[i] = 0`、`neg_cin[i] = 0`。
3. **S6 叶子寄存器按组时钟门控**：
   每个扩展组 `g` 的 S6 叶子寄存器（37 FF）由 `rst_n & r5_valid & r5_group_active[g]` 独立使能，在运行高精度（TF32/FP16/BF16/INT8）时，所有闲置扩展组的 S6 叶子寄存器（如 `E256` 的 12×37 = **444 FF**）全部关闭时钟，并在 S7 读侧钳零输入 CSA 树。

### 3.4 S7 CSA 树扩展至 `TOTAL_GROUPS = 16`（覆盖 `E256`）
- 现有 [dp_final_csa_sum.v](../../../verilog/arithmetic/dp_final_csa_sum.v) 已支持 `OPERANDS = 2..16`（最多 14 组 + C + `cin_sum`）。
- 仅需新增 `OPERANDS = 17..18` 分支（用于 15–16 组 + C + `cin_sum`）：第一级 4× `4:2` 压 16 组 → 8 行，与 `C`、`cin_sum` 共 10 行经平衡 `4:2/3:2` 压至 2 行进唯一 CPA，保持 **L=8 / II=1**，无需复制扩展支路与双行 MUX！

---

## 4. 接口可选项（待您拍板确认）

实施统一参数化 `dp_top` 时，建议顺带确认以下两项接口演进是否本轮一并落地：

1. **握手模式**：
   - **选项 A（默认推荐先保持兼容）**：保留当前 `in_a/b/c_valid` + `out_a/b/c_ready` 原子握手，让现有 `run_dp_top_eval.py` 与验证脚本零改造直接回归；可另加可选参数 `SINGLE_VALID = 0/1` 供后续 4×4 阵列集成时切换为无组合环的单 `in_valid`。
   - **选项 B**：直接精简为单 `in_valid`（同步改造所有 TB）。
2. **输出累加类型宽度（`in_c_datatype` / `out_d_datatype`）**：
   - **选项 A（当前 v2.0 保持 1-bit）**：`FP32=0 / INT32=1`，聚焦完成配比统一与 N12 DC 综合评估；
   - **选项 B（参考 Vortex `fmt_d` 扩为 2-bit）**：支持 `FP32 / INT32 / FP16 / BF16`（需同步在 S8 增加 FP16/BF16 RNE 打包分支与测试集）。
