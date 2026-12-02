> 功能：汇总多精度 DP / Cube v2.0 统一规格入口与阅读路径；范围：System/Array 边界与单 DP 三层微架构；版本：v2.0；修改时间：2026-12-02 10:15:00 +08:00；对应代码：统一参数化纯 Verilog 顶层 [dp_top.v](../verilog/top/dp_top.v) 与清单 [files.f](../verilog/files.f)；Chisel 与阵列尚未实施。

# 多精度 DP / Cube 设计规范（v2.0）

本规范定义当前定版的 **v2.0 统一参数化多精度点积单元（DP）** 微架构合同。所有历史分散顶层（`dp_top_mixed.v`、`dp_top_lowp.v`、`dp_mixed_global_align.v`）与旧版 v1.x 规格文档已收敛清理，正文仅展示当前有效且与活跃 RTL（`src/verilog/`）一一对应的设计。

## 1. 快速阅读路径

| 阅读目的 | 入口文档 |
|---|---|
| **系统目标与阵列边界** | [系统范围](system/system-scope.md) · [TensorCore (16×4)](system/tensorcore.md) · [DP-Group (4×4)](system/dp-group.md) |
| **DP 全景与 S1–S8 流水** | [DP 微架构总纲](dp/README.md) |
| **公共数值、位宽与接口** | [数值格式与特殊值](dp/common/numerics-and-formats.md) · [逐级定点位宽 (`L27/G37`)](dp/common/stage-bitwidths.md) · [顶层接口与布局](dp/common/interface-and-layout.md) |
| **Lane 层（S1–S4）** | [Lane 总览](dp/lane/README.md) · [Full](dp/lane/dp_lane_full.md) · [QE](dp/lane/dp_lane_qe.md) · [Q](dp/lane/dp_lane_q.md) · [E](dp/lane/dp_lane_e.md) |
| **Group 层（S1–S5）** | [Group 总览与统一 S5 契约](dp/group/README.md) · [Full](dp/group/dp_group_full.md) · [QE](dp/group/dp_group_qe.md) · [Q](dp/group/dp_group_q.md) · [E](dp/group/dp_group_e.md) |
| **DP-Top 层（S5–S8 与配比拼接）** | [DP-Top 总览](dp/dptop/README.md) · [S5–S8 共享后端](dp/dptop/pipeline-and-backend.md) · [任意算力配比拼接合同](dp/dptop/ratio-composition.md) |
| **验证、DC 综合与 GLS/SAIF 功耗** | [验证与 PPA 合同](dp/verification-and-ppa.md) · [测试框架说明](../../test/doc/framework.md) · [数据集与功耗对接](../../test/doc/datasets-and-power-gls.md) |
| **版本控制与变更记录** | [文档控制规则](document-control.md) · [版本记录](CHANGELOG.md) |

## 2. v2.0 定版核心参数摘要

| 维度 | v2.0 锁定定义 |
|---|---|
| **唯一顶层核心** | [dp_top.v](../verilog/top/dp_top.v)，四元组 `(NUM_BASE, NUM_QE, NUM_Q, NUM_E)` 支持 `1..16` Group 任意合法配比，12 个命名顶层均为薄壳 Wrapper |
| **支持格式（11 种）** | TF32、FP16、BF16、MXFP8 (E4M3/E5M2)、MXFP6 (E3M2/E2M3)、MXFP4 (E2M1)、NVFP4 (E2M1)、HiF4 (S1P2)、INT8 |
| **精度窗口** | `LOCAL_W = 27`（`P = 25`）、`GLOBAL_W = 37`（`GLOBAL_MAG_W = 36`），经 `dataset_v1`（308,500 笔）验证与 NVIDIA B200 齐平 |
| **流水与接口** | 固定 **L=8、II=1**、三源原子握手、1-bit FP32/INT32 C/D 类型、同步低有效复位 `rst_n` |
| **核心电路优化** | 2 层统一解包 · 共享可分裂乘法器 · E 零移位窄通路 · Q 零 Scale 乘法器 · 四类 Group 统一 S5 6-端口契约（去 `out_z`/`in_z`）· C 单向 24-bit 右移 · S3/S6 两级延迟反码 · 可扩展 2..18 源 CSA 压缩树 · 无比较器 26-bit Subnormal 右移器 |
| **标准验证状态** | 全部 13 顶层 Verilator `-Wall` 0 警告；全部 9 种主配比通过 `dataset_power_multik_v1` 原生多 K 验证与跨配比 100% SHA-256 逐比特一致 |
