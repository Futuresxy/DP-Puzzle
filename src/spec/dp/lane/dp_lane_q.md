> 功能：定义 Q4 专用 lane v2.0 窄输入移位器、S3 延迟反码与 S4 扁平 CSA；范围：四种 MXFP8/6 的 S1–S4 与公共 MAX 接口；版本：v2.0；修改时间：2026-12-02 02:26:00 +0800；对应代码：[dp_lane_q.v](../../../verilog/lane/dp_lane_q.v)、[dp_lane_unpack_q.v](../../../verilog/unpack/dp_lane_unpack_q.v)、[dp_decode_q_byte.v](../../../verilog/unpack/dp_decode_q_byte.v)、[dp_rtz_shift.v](../../../verilog/arithmetic/dp_rtz_shift.v)。

# Q4 专用 lane（v2.0）

`v1.10 → v2.0`：~~默认 `LOCAL_W=28`、独立旧解包 `dp_operand_unpack_q`、S3 全宽 `IN_W=28` 移位器与 4×29b 补码增一器、S4 3-CPA `dp_sum_tree`、以及未被 group 消费的死 `r3_anchor -> out_anchor` 寄存器~~ → 锁定 `LOCAL_W=27`；S1 复用统一积木 `dp_decode_q_byte` 与打包 `dp_lib_DFFE`；S3 采用 **`IN_W=8` 窄输入 `dp_rtz_shift`**（静态裁剪 19 位恒零输入）+ **1 级 XOR 反码与 3b `cin_sum`**（消除 112-bit 补码进位链）；S4 改 **扁平 `dp_csa_4to2 + dp_csa_3to2` + 唯一 30b CPA**；删除死 `out_anchor`（-12 FF/lane）。

## 1. 能力与接口边界

- 仅支持四种 Q 格式：MXFP8（E4M3 / E5M2）与 MXFP6（E3M2 / E2M3），无 T / H / E / INT8 通路。
- S1 由 [dp_lane_unpack_q.v](../../../verilog/unpack/dp_lane_unpack_q.v) 复用 [dp_decode_q_byte.v](../../../verilog/unpack/dp_decode_q_byte.v)（每 byte 共享 1 个 5-bit re-bias 加法器统一至 `bias=15`）并在 S1 前完成符号、active 与特殊值预配对（3 组打包 `dp_lib_DFFE`，85 FF/lane）。
- `in_valid` 由 [Q8 group](../group/dp_group_q.md) 在入口单次过滤合法 Q 请求；S4 输出接口收敛为 `{out_valid, out_sop, out_special, out_all_negative}`（不再冗余透传 `out_anchor`）。

## 2. S1–S4 流水与定点格式

默认 `LOCAL_W = 27`，`LEAF_W = 28`，`LANE_SOP_W = 30`（`P = LOCAL_W - 2 = 25`）。

| 阶段 | v2.0 计算与电路优化 | 打包寄存器主体 |
| --- | --- | --- |
| **S1** | `dp_lane_unpack_q`（4× `dp_decode_q_byte` + 预配对） | 每侧 4×U4（I1F3）、4×U5（bias15）、符号/active/special/all_neg |
| **S2** | 4× unsigned 4×4 乘法 + 4× U6 指数和 + 4 路 `dp_max_tree`；组合接收 `in_group_max` | 单 `dp_lib_DFFE`：`4×U8`、`4×U6`、`4b neg`、`4b active`、`U6 anchor`、special、all_neg |
| **S3** | 4× **`dp_rtz_shift #(.W(27), .SHIFT_W(6), .IN_W(8))`** + **1 级 XOR 反码** + 3b `cin_sum` | 单 `dp_lib_DFFE`：`4×S28 反码叶`（I2F25）、3b `r3_cin_sum`、special、all_neg |
| **S4** | **扁平 `dp_csa_4to2 + dp_csa_3to2`**（吸收 `r3_cin_sum`）+ **唯一 30b CPA** | 单 `dp_lib_DFFE`：`S30 out_sop`（I4F25）、`out_special`、`out_all_negative` |

## 3. 验证状态

- Verilator 5.050 `-Wall` lint：0 error / 0 warning（含 `dp_group_q` 与 `dp_top_t8h16q64e64`）。
- 70,000 周期混合随机/边界等价仿真：经由 `dp_group_q` 对照 `dp_group` v2.0，38,083 笔 Q 请求 **100% bit-exact（0 mismatch）**。
