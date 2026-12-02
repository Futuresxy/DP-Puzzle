> 功能：概述统一参数化 dp_top 顶层组织与后端/配比文档索引；范围：DP-Top 层（S5–S8 与多配比拼接）；版本：v2.0；修改时间：2026-12-02 10:12:00 +08:00；对应代码：[dp_top.v](../../../verilog/top/dp_top.v)、[dp_global_align.v](../../../verilog/top/common/dp_global_align.v)、[dp_final_csa_sum.v](../../../verilog/arithmetic/dp_final_csa_sum.v)、[dp_fp32_round.v](../../../verilog/arithmetic/dp_fp32_round.v)。

# DP-Top 层微架构总览（Unified Parameterized Top）

v2.0 将历史上分散维护的多份顶层核心（原 `dp_top_mixed.v`、`dp_top_lowp.v`、`dp_mixed_global_align.v`）彻底删除并收敛为**唯一参数化顶层 [dp_top.v](../../../verilog/top/dp_top.v)**。

## 1. 模块层级（Module Hierarchy）

```text
dp_top_<ratio> (薄壳配比 Wrapper，仅绑定四元组参数)
 └── dp_top (唯一参数化核心，L=8, II=1, LOCAL_W=27, GLOBAL_W=37)
      ├── [0 .. NUM_BASE-1]   dp_group     (2 × dp_lane, 全格式 + INT8)
      ├── [BASE .. Q_LO-1]    dp_group_qe  (2 × dp_lane_qe, Q/E 专用)
      ├── [Q_LO .. E_LO-1]    dp_group_q   (2 × dp_lane_q, 纯 Q 专用)
      ├── [E_LO .. TOTAL-1]   dp_group_e   (2 × dp_lane_e, 纯 E 专用)
      ├── S5 C 通路           dp_c_unpack  (原始 32b C 延迟 4 拍后在 S5 解包)
      ├── S6 全局对齐         dp_global_align (N = TOTAL_GROUPS + 1 源，支持 in_source_active)
      ├── S7 最终规约         dp_final_csa_sum (OPERANDS = N + 1 = 2..18 压缩树 + 唯一 CPA)
      └── S8 浮点输出         dp_fp32_round (规格化 + 无比较器 Subnormal 移位 + 25b RNE)
```

## 2. 本目录文档分工

| 文档 | 核心内容 |
|---|---|
| [pipeline-and-backend.md](pipeline-and-backend.md) | S5–S8 共享后端详细微架构：`C` 延迟与解包、去 `in_z` 的 `dp_global_align`、可扩展 `dp_final_csa_sum`、无比较器 `dp_fp32_round` |
| [ratio-composition.md](ratio-composition.md) | 任意算力配比拼接机制：四元组静态约束、编译期零开销裁剪（`ALLOW_INT8 / HAS_HETERO`）、异构动态参与掩码、紧凑 `HIF4_SLOT` 与 12 个命名薄壳 Wrapper 清单 |
