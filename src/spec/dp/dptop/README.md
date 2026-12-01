> 功能：定义 DP 顶层规格目录与后端边界；范围：请求/分发、C、S6 全局对齐、S7 规约、S8 输出和 E64 接入；版本：v2.0；修改时间：2026-12-02 01:38:00 +0800；对应代码：[dp_top.v](../../../verilog/top/dp_top.v)、[dp_c_unpack.v](../../../verilog/unpack/dp_c_unpack.v)、[dp_global_align.v](../../../verilog/top/common/dp_global_align.v)、[dp_final_csa_sum.v](../../../verilog/arithmetic/dp_final_csa_sum.v)、[dp_fp32_round.v](../../../verilog/arithmetic/dp_fp32_round.v)、[共用 CModel 后端](../../../cmodel/lib/top/backend.cpp)、[dp_top_e.v](../../../verilog/top/dp_top_e.v)；Chisel 尚未实现。

当前基础 `dp_top` 已完成 [v2.0 微架构规范](dp-top-v2.0.md) 的 S1–S8 全流水重构，锁定 `LOCAL_W=27` / `GLOBAL_W=37`（`GROUPS=1..14` 可扩展）并通过 11 格式 308,500 用例 100% bit-exact 与 B200 精度回归（历史 [v1.8 合同](dp-top-v1.8.md)保留对照）；三个既有混合顶层及 Q32E64 已同步接入统一解包、S3/S4 与 S8 重构模块。

# dptop：接口、全局对齐与输出

顶层实例化 G=K_FP16/4 个基本组，默认 G=4；单笔输出 scaled_dot(A,B)+C。G 组及一份 C 对应 G+1 个最终规约源。顶层没有跨请求累加状态，输入为 A/B/C 原子接收，输出无背压。

先读 [十一种顶层架构与模块角色](top-architectures.md)，区分对外综合入口、共用实现核心及兼容入口。

## 1. 接口和整体组织

| 主题 | 规格 |
| --- | --- |
| 完整端口、datatype、内部 token | [interface.md](interface.md) |
| A/B 位切片、scale 广播、HiF4 元数据 | [layout-and-scales.md](layout-and-scales.md) |
| 各层所有权、S6 新源接入与观察时刻 | [module-hierarchy.md](module-hierarchy.md) |
| 逐请求模式、valid/bubble、last、复位 | [control.md](control.md) |
| S1–S8 及 L9 静态探索边界 | [pipeline.md](pipeline.md) |

## 2. 顶层计算模块

| 阶段 | 计算单元 | 默认数值出口（v2.0） | 详细规格 |
| --- | --- | --- | --- |
| S1–S4 | 一份 C raw32 与类型传递 | 原始编码，不重复保存解包记录 | [interface.md](interface.md) |
| S5 | FP32 C 解包（无 LZD）与 INT32 补码直通旁路 | FP32 存符号+M24+anchor+special；INT32 存补码 `r5_c_int` | [dp-top-v2.0.md](dp-top-v2.0.md#61-stage-5-c-通道解包与-int32-直接旁路) |
| S6 | G 组+C 的 `E_max`、组双向 36b / C 单向 24b 右移、延迟 `+1` 反码 | 五路 37 位反码叶（浮点 F35）+ 3 位 `cin_sum` | [global-align.md](global-align.md) |
| S7 | 可扩展 `N=2..15` 平衡 CSA 压缩树（6 源并行 3:2+3:2→4:2）+ 唯一 CPA | 40 位 TC，浮点 S1I4F35 | [dp-top-v2.0.md](dp-top-v2.0.md#63-stage-7-可扩展-csa-累加树) |
| S8 | 11b 指数 + 单 40b 左移 + 26b Sticky 次正规右移 + 25b RNE 增量器 | FP32 或 INT32 回绕（INT8 下隔离 FP32 逻辑） | [dp-top-v2.0.md](dp-top-v2.0.md#64-stage-8-fp32-规格化rne-舍入与输出打包) |

`GLOBAL_W` 独立控制 S6 含符号窗口，v2.0 默认 **37**；幅值移位网络宽 `GLOBAL_W−1 = 36`（历史 v1.8/v1.9 混合顶层默认 40 保持对照）。源 token 的 `msb_exp`（原 `A_raw`）已吸收各自 F，S6 按 `norm_exp`（`compare_exp`）选 `E_max`，按 `net = msb_exp − E_max` 移位，C 通道因 `c_z = 0` 退化为单向右移 `E_max − c_anchor`。主实现的整数结构落位、特殊值及完整增长位继续按共用合同执行。

## 3. E64 专用前端接入

[E8 lane](../lane/dp_lane_E.md) 和 [E16 group](../group/dp_group_E.md) 提出 4×E16 的 E64 前端。用户已明确兼容 group 输出字段、默认 M31 和 S5 到达拍，因此 S5 C 解包及 S6–S8 的算法、补零和寄存位置可复用。

E-only 接入口限制合法格式为 MXFP4/NVFP4/HiF4、C/D 为 FP32；HiF4 新坐标由 group 生成正确的 magnitude/A_raw/z。该前端通过 CModel 的静态 frontend 配置及 RTL 顶层 dp_top_e 接入。CModel 共用后端函数；RTL 共用 C 解包、全局对齐、平衡树及 FP32 舍入模块定义，流水寄存器由各自 top 持有。E 顶层删除整数落位、类型寄存和 INT32 输出选择。后端复用不构成新的频率/PPA 通过证据。

## 4. 候选与验证入口

[统一可配置参数化顶层方案（v2.1-draft，待评审）](unified-ratio-top-proposal.md) 提出以单一 `dp_top` 按 `(NUM_BASE_GROUPS, NUM_QE_GROUPS, NUM_Q_GROUPS, NUM_E_GROUPS, ENABLE_INT8)` 零重复生成全部算力配比。[独立整体对齐](independent-align.md) 为后续另一架构候选，不能混入当前主实现。[实现映射](../implementation/verilog.md)、[CModel](../implementation/cmodel.md) 和 [资源统计](../implementation/resource-accounting.md) 统一追踪各层源码、快照、验证和 PPA 来源。架构图仍保留在 [draw.io](../draw.io/dp_arch.drawio)。

## 5. 混合低精度扩展

[混合顶层合同](mixed-precision-expansion.md) 定义现用 dp_top_t8h16q32e96、dp_top_t8h16q32e128、dp_top_t8h16q64e128_opt。基础四组和新增 E/QE 分支共用 S5 token；S6 先合并带参与资格的指数 MAX，再逐源对齐；S7 分支求和，高精度旁路扩展合并，S8 只做一次最终编码。N=7/9 时默认总和宽为 43/44，保持 L8/II=1。源参与、有限非零、特殊值与负零分别处理，避免闲置 token 污染结果。

三个现用固定配比顶层与原多精度/E 顶层独立导出和验证；原接口表描述原顶层，新增物理组宽度见混合顶层合同。

## 6. 四组低精度独立顶层

[低精度顶层](low-precision-tops.md) 定义 dp_top_e64 与 dp_top_q32e64，共用五源后端，分别使用四个 E/QE group，保持 L8/II=1。

## 7. Q 专用扩展与 E192/E256 合同

[T8H16Q64E64](t8h16q64e64.md) 新增四个 Q8 group，只在 Q 请求参与；九源后端、S44、L8/II=1 保持既有混合骨架，E 仍只使用四个基础组。新增前端的功能验证与时序验收独立记录。

[E192/E256 合同](e192-e256-expansion-analysis.md)定义 13/17 源同周期全局对齐及 S44/S45 规约；两种顶层保持 L8/II=1，扩展支路分别为 3/5 个 CSA4:2，再与基础+C两行合并、片选后进入唯一 CPA。

新增 [QE192/QE256 v1.12](qe192-qe256-expansion.md)：基础四组加 8/12 个 QE 组，形成 T8H16Q96E192 / T8H16Q128E256；同周期 MAX/移位及 CSA 规约，L8/II=1。
