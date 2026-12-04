> 功能：定义纯 Q 专用 Lane（Q4：MXFP8/MXFP6）的 S1–S4 微架构设计；范围：纯 4×4 乘法、U5/U6 指数对齐与扁平求和；版本：v2.0.1；修改时间：2026-12-04 13:42:00 +08:00；对应代码：[dp_lane_q.v](../../../verilog/lane/dp_lane_q.v)、[dp_lane_unpack_q.v](../../../verilog/unpack/dp_lane_unpack_q.v)、[dp_decode_q_byte.v](../../../verilog/unpack/dp_decode_q_byte.v)。

# Q 专用 Lane：`dp_lane_q`（Q4：MXFP8 / MXFP6）

`dp_lane_q` 用于纯 Q 算力扩展配置（如独立 `Q32` 与混合 `T8H16Q64E64`），仅支持 4 种 Q 格式（`MXFP8 E4M3/E5M2`、`MXFP6 E3M2/E2M3`），彻底剥离 T/H/E/INT8 与 HiF4 全部电路。

## 1. S1–S4 极简数据流

1. **S1（[dp_lane_unpack_q.v](../../../verilog/unpack/dp_lane_unpack_q.v)）**：复用 4 组 `dp_decode_q_byte` 解码 4 对 8-bit 输入，输出 4 对 4-bit 尾数、5-bit 指数（`DP_Q_EXP_W = 5`）、乘积符号、有效位及乘积级特殊值标志。
2. **S2**：**仅实例化 4 个 `4×4 -> 8b` 无符号乘法器**，并行完成 4 路 6-bit 乘积指数相加与 4-way 局部 `MAX`，向上输出 `out_candidate[5:0]` 与 Group 另一 Lane 竞争公共 `group_max`。
3. **S3**：4 路 8-bit 乘积按 `shift = group_max - prod_exp` 经过 4 个极窄 `IN_W=8` 右移器（`dp_rtz_shift`）对齐至 `LOCAL_W=27`；负数采用 1 级 XOR 反码 + 3-bit `cin_sum` 延迟加一。
4. **S4**：扁平 `4:2 + 3:2 CSA` + 唯一 `30-bit CPA` 规约 4 个 28-bit 叶子与 `cin_sum`，输出格式 `S1 I4 F25`（`LANE_SOP_W = 30`）。

## 2. 相比 `dp_lane_qe` 的额外收益

- 乘法器数量减半（8 个 `4×4` → **4 个 `4×4`**）；
- 彻底删除 E 路径的 4 路融合 Pair 加法器、HiF4 `e1/e2` 寄存器与 3-way 常量拼接 MUX；
- 与 `dp_lane` 保持精确 4 级流水对齐，可直接与 Base Group 并联拼接。
