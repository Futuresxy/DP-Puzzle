> 功能：定义 scale 无偏解包与容器 MSB / 归一化指数计算；范围：dp_top v2.0；版本：v2.0；修改时间：2026-12-02 00:25:00 +08:00；对应代码：[dp_group.v](../../../verilog/group/dp_group.v)、[dp_scale_unpack.v](../../../verilog/unpack/dp_scale_unpack.v)、[dp_lzd.v](../../../verilog/arithmetic/dp_lzd.v)。

# scale 无偏解包与容器指数计算（v2.0）

## 1. S1 scale 共享解包

`dp_scale_unpack` 使用**单个共享 8-bit 减法器**完成各块缩放格式的去偏置指数与 I1F3 无符号尾数解码（`UNBIASED_EXPONENT=1` 默认开启；仅历史 `dp_top_e` 保留 `0`）：

| 格式 | 原始位域 | 去偏置指数（signed 8b） | 无符号尾数（I1F3） | NaN 判定 |
| --- | --- | --- | --- | --- |
| `SC_E8M0` | `raw[7:0]` | `raw - 127` | `4'b1000` (1.0) | `&raw` (`0xFF`) |
| `SC_E6M2` | `exp=raw[7:2], frac=raw[1:0]` | `exp - 48` | `{1'b1, frac, 1'b0}` | `&raw` (`0xFF`) |
| `SC_E4M3` | `exp=raw[6:3], frac=raw[2:0]` | `(exp != 0 ? exp : 1) - 7` | `{exp != 0, frac}` | `&raw[6:0]` |
| `SC_NONE` | — | `0` | `4'b1000` (1.0) | `0` |

## 2. S2 scale 乘法与 S3 容器 MSB 指数

- **S1–S4 门控策略**：`scale_exp` 寄存器仅在 `SC_NONE == 0` 时更新；4×4 `u_scale_pair_mul` 与 `r2/r3/r4_scale_coeff` 仅在 `NVFP4 / HiF4` 时使能与更新，其余 9 种格式全部关时钟，减少 96 FF/`dp_top` 无效翻转。
- **S3 精确 10-bit `msb_exp` 计算**：移除 32-bit 有符号运行期函数计算，直接以 `ANCHOR_W = 10` 完成三项加法（公式中 `COORD_OFFSET` 为格式不变量，独立于 `LOCAL_W`）：

$$
\text{msb\_exp} = \text{prod\_exp\_max} + \text{scale\_exp\_sum} + (\text{MAG\_W} - 1 - F_{\text{group}} - 2 \cdot \text{bias}_{\text{elem}})
$$

| 格式 | `TF32` | `BF16` | `FP16` | `MXFP8/6 (Q)` | `MXFP4` | `NVFP4 / HiF4` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `COORD_OFFSET` | `-252` | `-251` | `-27` | `-26` | `+9` | `+11` |

## 3. S5 缩放、无加法器 LZD 与输出 Token 门控

- **14×8 scale 乘法**：仅 `NVFP4 / HiF4` 在 S5 对 `abs_group_sum[29:16]`（14b）与 `r4_scale_coeff`（8b）执行无符号乘法，结果左移补齐 `SCALE_LOW_PAD = 8` 位进 `MAG_W = 30`；其余格式旁路。
- **无加法器 LZD（[dp_lzd.v](../../../verilog/arithmetic/dp_lzd.v)）**：4-bit 组合 LUT 基础块（每 4 bit 仅 4 门，无加法器）+ 最大 2 的幂拆分树（`HIGH = 2^K`），将跨层计数合并退化为纯位拼接 `{1'b1, low_count}`，直接压缩 S5 关键路径。
- **输出指数与 S5 门控**：`out_anchor = msb_exp`（供 S6 `A_raw - E_max` 移位）、`out_compare_exp = msb_exp - leading_zeros`（供 S6 `E_max` 选举），零/特殊源与 `INT8` 屏蔽为 `0`；`out_magnitude` 分三段门控（MXFP4 关低 16b，NVFP4/HiF4/INT8 关低 8b），浮点元数据（24 FF/group）在 `INT8` 时全关时钟。
