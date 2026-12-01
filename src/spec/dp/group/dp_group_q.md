> 功能：定义 Q8 专用 group v2.0 精简架构与无 `out_z` 统一输出接口；范围：两条 Q4 lane 的 S1–S5 与公共 token 输出；版本：v2.0；修改时间：2026-12-02 02:27:00 +0800；对应代码：[dp_group_q.v](../../../verilog/group/dp_group_q.v)、[dp_lane_q.v](../../../verilog/lane/dp_lane_q.v)、[dp_lzd.v](../../../verilog/arithmetic/dp_lzd.v)。

# Q8 专用 group（v2.0）

包含两条 [Q4 lane](../lane/dp_lane_q.md)（A/B 各 64-bit），仅支持四种 MXFP8/6 格式，scale 固定为 E8M0（每侧 8-bit），无 scale 尾数乘法及 HiF4 元数据端口，输出端口与 [dp_group](README.md) **1:1 对齐**（L=5 / II=1）。

`v1.10 → v2.0`：~~默认 `LOCAL_W=28`（U31）、未消费的 lane `out_anchor` 端口、分散非打包 DFFE 及冗余 10-bit `out_z` 减法器~~ → 锁定 `LOCAL_W=27`（`MAG_W=30`，I5F25）；接入 v2.0 `dp_lane_q`（消除 224-bit S3 补码器与 24 个死 `anchor` FF/group）；移除 `out_z` 端口与减法器；采用无加法器 4-bit LUT + 2^K 分治 `dp_lzd`；统一 `msb_exp`/`norm_exp` 命名与同使能打包 `dp_lib_DFFE`。

## 1. S1–S5 流水

- **入口过滤**：仅在 `dp_group_q` 入口执行一次 `q_request = in_valid & (MX8_E4M3 <= in_datatype <= MX6_E2M3)`，驱动两 lane 与 scale 流水，非 Q 请求静默门控不翻转。
- **S1–S4 scale 与坐标**：S1 计算无偏 E8M0 指数 `raw - 127`（S8）与 `scale_nan`（`&raw`）；S2 求 9b 有符号 `scale_exp_sum` 并捕获两 lane 公共 `group_prod_exp_max`（U6）；S3 提前计算 10b `msb_exp = prod_exp_max + scale_exp_sum + Q_MSB_OFFSET`；S4 延迟对齐。
- **S5 组求和、LZD 与输出**：两 lane S30 和合并为 S31，取 U30 幅值与独立符号（含全负零规则）；合并两 lane 特殊标志并与 `r4_scale_nan` 处理 `scale_nan * Inf → Invalid`（与 `dp_group` 严格一致）；通过无加法器 `dp_lzd(W=30)` 计算 `norm_exp = msb_exp - leading_zeros`。

## 2. S5 输出接口（与 `dp_group` 1:1 对齐）

默认 `LOCAL_W = 27`，`GROUP_W = 31`，`MAG_W = 30`（I5F25）。

| S5 输出端口 | 默认宽度 | 语义 |
| --- | --- | --- |
| `out_valid` | 1 | L=5 / II=1 |
| `out_negative` | 1 | 独立符号（含全负零规则） |
| `out_magnitude` | U30 | 未规格化幅值（`M = LOCAL_W + 3`） |
| `out_anchor` | S10 | 容器顶位指数 `msb_exp` |
| `out_compare_exp` | S10 | 有限非零时 `msb_exp - lzd30`；其余置 0 |
| `out_special` | 4 | `{nan, invalid, pos_inf, neg_inf}` |

有限数值不变量：`value = (-1)^negative × magnitude × 2^(msb_exp - (M - 1))`。

## 3. 验证状态

- Verilator 5.050 `-Wall` lint：0 error / 0 warning（`dp_group_q`）。
- 70,000 周期混合随机/边界等价仿真：38,083 笔 Q 请求与 `dp_group` v2.0 全部 6 个输出端口 **100% bit-exact（0 mismatch）**。
