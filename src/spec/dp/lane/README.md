> 功能：定义 lane 规格目录与计算边界；范围：全精度 T1H2Q4E8 与 E8 / Q4 / Q4E8 专用变体（S1–S4）；版本：v2.0；修改时间：2026-12-02 02:26:00 +0800；对应代码：[dp_lane.v](../../../verilog/lane/dp_lane.v)、[dp_lane_e.v](../../../verilog/lane/dp_lane_e.v)、[dp_lane_q.v](../../../verilog/lane/dp_lane_q.v)、[dp_lane_qe.v](../../../verilog/lane/dp_lane_qe.v)、[dp_mul_unit.v](../../../verilog/lane/dp_mul_unit.v)、[dp_lane_align.v](../../../verilog/lane/dp_lane_align.v)。

# lane：解包、元素乘法与局部规约（v2.0）

每条 lane 对应 32-bit A 与 32-bit B，按 datatype 解释为 T1 / H2 / Q4 / E8（INT8 为 4 项）；两条 lane 组成一个基本组。全精度 `dp_lane` 及三类专用变体（`dp_lane_e`、`dp_lane_q`、`dp_lane_qe`）均已完成 **v2.0 微架构重构**（默认 `LOCAL_W = 27`，`LEAF_W = 28`，`LANE_SOP_W = 30`）。

## 1. 四类 Lane 能力与文档索引

| Lane 类型 | 支持格式 | 流水深度 | v2.0 核心微架构 | 详细规格 |
| --- | --- | --- | --- | --- |
| **全精度 `dp_lane`** | T/H/Q/E/INT8（11 种） | S1–S4 | `dp_lane_unpack(QE_ONLY=0)` + 2× `dp_mul_unit`(30b 重组) + 4 路 MAX + 专用移位器/单 10b FP4 + S3 反码 / S4 CSA 单 CPA | [dp-top-v2.0.md](../dptop/dp-top-v2.0.md) |
| **QE 混合 `dp_lane_qe`** | Q4 + E8（7 种） | S1–S4 | `dp_lane_unpack(QE_ONLY=1)` + 8×(4×4) 乘 / 4× Q 指数 / 4 路 MAX + `dp_lane_align(QE_ONLY=1)` + S4 CSA 单 CPA + Q/E 互斥门控 | [dp_lane_qe.md](dp_lane_qe.md) |
| **Q 专用 `dp_lane_q`** | MXFP8/6（4 种） | S1–S4 | `dp_lane_unpack_q` + 4×(4×4) 乘 + 4 路 MAX + 4× `IN_W=8` RTZ + S3 反码 / S4 CSA 单 CPA | [dp_lane_q.md](dp_lane_q.md) |
| **E 专用 `dp_lane_e`** | MXFP4/NVFP4/HiF4（3 种） | S1–S3 | `dp_lane_unpack_e` + 8×(4×4) 乘 + 4× 单 10b 融合 `±a ± b` + S3 4:2 CSA 单 12b CPA + 3 路常量拼接 `e2` 融合（S14） | [dp_lane_E.md](dp_lane_E.md) |

## 2. 共用底层积木与设计规范

- **统一两层解包**：`dp_decode_q_byte`、`dp_decode_e_nibble`、`dp_decode_th_int` 三块纯组合积木作为单一真值源，由 `dp_lane_unpack(QE_ONLY=0/1)`、`dp_lane_unpack_q`、`dp_lane_unpack_e` 分别装配与同使能打包 `dp_lib_DFFE`。
- **S3→S4 延迟 `+1` 反码与扁平 CSA**：全精度、QE、Q 三类 lane 均在 S3 采用 1 级 XOR 反码 + 3-bit `cin_sum`，在 S4 采用 `dp_csa_4to2 + dp_csa_3to2 + 唯一 30b CPA` 取代旧 3-CPA 递归树；E-only lane 在 S2 用单 10b 融合 `±a ± b` 消除 8 个 9b 取反器，S3 用 `dp_csa_4to2 + 单 12b CPA`。
- **全格式精细门控**：所有 DFF 统一使用 `dp_lib_DFFRU`（控制同步低有效复位）与 `dp_lib_DFFE`（数据通路按源级精度使能、目标级读侧清零掩码），支持逐拍无气泡切换任意合法格式。
- **向下衔接**：各 lane 输出至对应 [group 规格目录](../group/README.md)；历史细则与共用数值格式见 [unpack.md](unpack.md)、[multiplier-sharing.md](multiplier-sharing.md)、[shifter-sharing.md](shifter-sharing.md)。
