> 功能：定义系统层级边界、硬约束与优化目标；范围：TensorCore、DP-Group、单 DP 及 DSE 衔接边界；版本：v2.0；修改时间：2026-12-02 10:05:00 +08:00；对应代码：单 DP 统一实现 [dp_top.v](../../verilog/top/dp_top.v)；阵列与 Chisel 尚未实现。

# 系统范围与设计目标（System Scope & Objectives）

## 1. 三级计算层级

本项目面向多精度 AI 张量计算架构设计，通过参数化单点积单元（Dot-Product Unit, DP）探索不同算力配比（Compute Ratio）的面积与功耗权衡，并以此构建计算阵列（Cube / TensorCore）。

| 层级 | 物理组织 | 核心职责 | 实现状态 |
|---|---|---|---|
| **TensorCore** | 16 行 × 4 列（共 64 个 DP） | 4 个 DP-Group 竖直拼接，形成矩阵计算核心 | 仅架构边界（[tensorcore.md](tensorcore.md)） |
| **DP-Group** | 4 × 4（共 16 个 DP） | 组内广播（Intra-group Broadcast），无组内脉动链 | 仅架构边界（[dp-group.md](dp-group.md)） |
| **DP** | 参数化 `1..16` Group 点积单元 | 单笔请求完成 `scaled_dot(A, B) + C`，标量输出 | **v2.0 已完整实现并验证**（[dp_top.v](../../verilog/top/dp_top.v)） |

## 2. 核心设计约束

| 约束维度 | 当前 v2.0 锁定规范 |
|---|---|
| **支持格式（11 种）** | `TF32`、`FP16`、`BF16`、`MXFP8 (E4M3/E5M2)`、`MXFP6 (E3M2/E2M3)`、`MXFP4 (E2M1)`、`NVFP4 (E2M1)`、`HiF4 (S1P2)`、`INT8`（不含 `HiF8`、`UINT8`） |
| **基础容量比例** | 基准 `T8H16Q32E64`（4 Base Group），`T:H:Q:E = 1:2:4:8`，`INT8` 同 `Q`；通过增加 `QE/Q/E` 专用 Group 支持 `1..16` Group 任意配比（最高 `Q128 / E256`） |
| **精度窗口** | 局部对齐窗口 `LOCAL_W = 27`（`P = 25` 小数位），全局对齐窗口 `GLOBAL_W = 37`（36-bit 无符号移位 + 1-bit 符号），经 `dataset_v1`（308,500 笔）验证与 NVIDIA B200 精度齐平 |
| **延迟与吞吐** | 固定 **8 级流水（L=8）**、**每拍一笔（II=1）**；无输出背压（No Output Backpressure），不支持跨请求内部累加器（C 依赖由上层调度） |
| **时序与 PPA 优先级** | 目标频率 1.41 GHz（当前 N12 DC 综合基准验证点 1.0 GHz）；满足功能、精度、吞吐与时序后，**功耗优先（Power-First）、面积其次（Area-Second）** |
| **接口时钟/复位** | 单时钟 `clock`，同步低有效复位 `rst_n`（仅复位控制/valid 寄存器，数据通路寄存器不复位，靠使能与有效位屏蔽） |

## 3. 工程交付边界

- **源码与冻结**：活跃 RTL 位于 `src/verilog/`（纯 Verilog-2005）；分析前统一冻结至 `hw/rtl/DP_verilog_<16位hash>/`（内容寻址、不可修改）。
- **验证与功耗数据**：统一测试框架与二进制数据集位于 [test/](../../../test/README.md)，提供 `dataset_v1`（B200 定标）与 `dataset_power_multik_v1`（日常原生多 K 回归 + 统一 Qwen3-8B 1,024 笔功耗激励）。
- **综合、功耗与 DSE**：单 DP 综合在 `hw/dc_syn/`，门级仿真 SAIF 功耗分析在 `hw/power/`，芯片级多核配比探索在 `ratio_dse/`。
