> 功能：定义纯 Q 专用 Group（Q8：MXFP8/MXFP6）的 S1–S5 微架构设计；范围：零 Scale 乘法器、无 HiF4 端口的纯 UE8M0 架构；版本：v2.0.1；修改时间：2026-12-04 13:42:00 +08:00；对应代码：[dp_group_q.v](../../../verilog/group/dp_group_q.v)、[dp_lane_q.v](../../../verilog/lane/dp_lane_q.v)、[dp_lzd.v](../../../verilog/arithmetic/dp_lzd.v)。

# Q 专用 Group：`dp_group_q`（Q8：MXFP8 / MXFP6）

`dp_group_q` 封装 2 个 [dp_lane_q.v](../../../verilog/lane/dp_lane_q.v)，面向纯 Q 独立配置 `Q32 (0,0,4,0)` 与纯 Q 扩展配置 `T8H16Q64E64 (4,0,4,0)`。

## 1. 核心架构简化（相比 `dp_group_qe`）

1. **零 Scale 乘法器（Zero Scale Multipliers）**：
   - MXFP8 / MXFP6 的 Block Scale 固定为纯 2 的幂 `UE8M0`，不需要 `dp_scale_unpack` 中的 E4M3/E6M2 解码，不需要 S2 `4×4` 系数乘法，也**完全删除 S5 的 `14×8` 无符号 Scale 乘法器**；
   - Scale 仅需检测 `0xFF`（NaN）并将 8-bit 偏置指数直接纳入 S3 10-bit 坐标加法器即可。
2. **零 HiF4 与 Scale 类型引脚**：
   - 端口彻底移除 `in_scale_datatype`、`in_e1_{a,b}`、`in_e2_{a,b}`；顶层配比器中该组不占用任何 `HIF4_SLOT`。
3. **单级入口请求过滤与统一 S5 出口**：
   - 入口单次判定 `q_request` 驱动内部门控；S5 经两 Lane 相加、取原码与 `U30` 无加法器 `dp_lzd` 后，输出与 `dp_group` 1:1 兼容的 6-端口令牌（格式 `S0 I5 F25`）。
