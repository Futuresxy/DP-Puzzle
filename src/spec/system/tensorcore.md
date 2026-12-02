> 功能：定义 TensorCore 16×4 阵列架构边界；范围：物理组织、组间连接与待决控制合同；版本：v2.0；修改时间：2026-12-02 10:05:00 +08:00；对应代码：阵列尚未实施；单 DP 入口 [dp_top.v](../../verilog/top/dp_top.v)。

# TensorCore：16×4 DP 阵列边界（Array Scope）

> **当前状态**：物理空间组织已确定；组间互连、L0 存储、指令切分与调度合同待审核后实施（当前不编写阵列 RTL）。

## 1. 空间组织与参数化坐标

TensorCore 由 `group_stack_count = 4` 个 [DP-Group](dp-group.md) 沿竖直方向拼接而成，每组 `group_rows × group_cols = 4 × 4` 个 DP，总计 `16 × 4 = 64` 个 DP。

- 坐标约定：行对应输出维度 `M`（全局行号 `g * group_rows + r`），列对应输出维度 `N`（列号 `c`）。
- 结构参数禁止硬编码，统一由 `group_rows`、`group_cols`、`group_stack_count` 派生。

## 2. 组间连接与待决边界

- **组内无脉动（Intra-group Broadcast）**：每个 4×4 DP-Group 内采用广播分发，不存在 DP 间逐拍转发链。
- **组间连接待决**：竖直拼接仅规定空间拓扑，组间采用广播、寄存转发还是脉动尚未定案，须结合 1.41 GHz 布线扇出与功耗分析决定。
- **后续阵列实施前须闭合的合同**：
  1. 逻辑指令（如 `M8N32` 或可变 `M/N`、`K_inst = K_native`）到物理 tile 的切分与尾块处理；
  2. L0 Buffer（A/B/C/Scale/HiF4 元数据）布局、带宽与 preload / compute / drain 重叠周期；
  3. 本地累加器（Local Accumulator）与跨指令 `C/D` RAW 依赖及驻留协议；
  4. 输出收集、背压排队及与单 DP 固定 `L=8` 的端到端延迟叠加。
