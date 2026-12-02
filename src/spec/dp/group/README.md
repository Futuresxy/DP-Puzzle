> 功能：定义四类 Group 的统一 S5 6-端口接口契约与横向裁剪对比；范围：S1–S5 Group 层（Full / QE / Q / E）；版本：v2.0；修改时间：2026-12-02 10:10:00 +08:00；对应代码：[dp_group.v](../../../verilog/group/dp_group.v)、[dp_group_qe.v](../../../verilog/group/dp_group_qe.v)、[dp_group_q.v](../../../verilog/group/dp_group_q.v)、[dp_group_e.v](../../../verilog/group/dp_group_e.v)。

# Group 层微架构总览与统一 S5 契约（S1–S5）

Group 是构成任意算力配比 `dp_top` 的**标准化可拼接积木（Composable Building Block）**。每个 Group 固定封装 **2 个同类型 Lane**（`T2 / H4 / Q8 / E16`），负责跨 Lane 公共指数 `MAX`、Block Scale 解包与乘法融合、两 Lane 归约（Sum + Abs）、前导零计数（LZD），并在 **S5 统一输出标准 6-端口组令牌（Group Token）**。

## 1. 统一 S5 6-端口输出契约（Plug-and-Play Contract）

v2.0 将全部四类 Group 的 S5 输出严格统一为相同的 6 个端口（彻底取消历史 `out_z` 与 S6 冗余减法器）：

| 输出端口 | 位宽（默认 `LOCAL_W=27`） | 语义说明 |
|---|---:|---|
| `out_valid` | `1` | 有效指示（固定 S5 出结果，与 `C` 解包同拍） |
| `out_negative` | `1` | 符号位（原码符号，含全负零 `-0.0` 标志） |
| `out_magnitude` | `MAG_W = 30` | 无符号定点数幅值（高对齐，低位无效段门控/硬接 0） |
| `out_anchor` | `ANCHOR_W = 10` | 有符号容器 MSB 指数（S3 预计算，供 S6 计算双向移位量） |
| `out_compare_exp` | `ANCHOR_W = 10` | 有符号 LZD 归一化指数（`out_anchor - lzd`，供 S6 全局 `MAX` 竞争） |
| `out_special` | `2` | 2-bit 闭环特殊值编码（`00=Finite, 01=+Inf, 10=-Inf, 11=NaN`，含 Scale NaN 合并） |

> **为什么统一 S5 契约至关重要？**
> 只要 `dp_group` / `dp_group_qe` / `dp_group_q` / `dp_group_e` 的 S5 输出端口、延迟与坐标定义 1:1 一致，顶层 [dp_top.v](../../../verilog/top/dp_top.v) 就能以同一循环实例化任意 `1..16` 个混合 Group，无需为不同配比重复编写不同的顶层核心或全局对齐模块。

## 2. 四类 Group 微架构横向对比

| Group 类型 | 内部 Lane | S5 Scale 尾数乘法 | S5 LZD 宽度 | S5 幅值触发器门控策略 | 核心优势 | 详细文档 |
|---|---|---|---|---|---|---|
| **Full (`dp_group`)** | 2 × `dp_lane` | 14×8 共享无符号乘法（NVFP4/HiF4） | `U30`（无加法器二分树 `dp_lzd`） | 3 段门控（14b / 8b / 8b） | 全格式 + INT8 旁路 | [dp_group_full.md](dp_group_full.md) |
| **QE (`dp_group_qe`)** | 2 × `dp_lane_qe` | 14×8 门控无符号乘法（仅 NVFP4/HiF4 使能） | `U30` | 3 段门控（14b / 8b / 8b）+ 2-bit 紧凑模式 | 省去 T/H/INT8 与宽乘法/移位 | [dp_group_qe.md](dp_group_qe.md) |
| **Q (`dp_group_q`)** | 2 × `dp_lane_q` | **无（0 个乘法器）**（纯 UE8M0 指数相加） | `U30` | 全 30b 仅 Q 有效时使能 | 零 Scale 乘法器、零 HiF4 端口 | [dp_group_q.md](dp_group_q.md) |
| **E (`dp_group_e`)** | 2 × `dp_lane_e` | 14×8 门控无符号乘法（S4 已提前完成 sum/abs） | **窄 `U22` LZD** | **仅 22 个 FF**（低 8b 硬接 `0`） | 最小面积与最低翻转功耗 | [dp_group_e.md](dp_group_e.md) |

## 3. S6–S8 组间汇聚、全局规约与 FP32 舍入专题文档

| 流水级 / 专题 | 文档入口 | 核心内容 |
|---|---|---|
| **S6 全局对齐与双向移位** | [global_shift/global_shift.md](global_shift/global_shift.md) | 异构参与屏蔽、全局 `E_max` 竞选、单核位反转双向移位 `dp_bidir_shift`、`C` 单向右移与延迟反码 |
| **S7 可变源数 CSA 与唯一 CPA** | [final_csa/final_csa.md](final_csa/final_csa.md) | 参数化 `OPERANDS (3..18)` 静态分档平衡树、v2.0 统一树取代 v1.9 分段 MUX 的原因与时序分析 |
| **S8 FP32 规格化与 RNE 舍入** | [norm/norm.md](norm/norm.md) | 宽 LZD + 单向左移规格化、26-bit 紧凑次正规保 Sticky 右移、统一 25-bit RNE 舍入与特殊值/INT32 出口 |
