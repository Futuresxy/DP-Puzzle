> 功能：定义 Q8E16 混合 group v2.0 2-bit 模式压缩、全级 Q/E 门控、3 段输出幅值门控与无 `out_z` 统一接口；范围：Q32E64 及混合 DP 的 QE 前端；版本：v2.0；修改时间：2026-12-02 02:27:00 +0800；对应代码：[dp_group_qe.v](../../../verilog/group/dp_group_qe.v)、[dp_lane_qe.v](../../../verilog/lane/dp_lane_qe.v)、[dp_scale_unpack.v](../../../verilog/unpack/dp_scale_unpack.v)、[dp_lzd.v](../../../verilog/arithmetic/dp_lzd.v)。

# Q8E16 专用 group（v2.0）

包含两条 [Q4E8 lane](../lane/dp_lane_qe.md)，支持 4 种 Q（MXFP8/6）与 3 种 E（MXFP4/NVFP4/HiF4），静态裁除 T / H / INT8，输出端口与 [dp_group](README.md) **1:1 对齐**（L=5 / II=1）。

`v1.9 → v2.0`：~~`ARCHITECTURE_V19` 兼容开关、4-bit `r1..r4_datatype`（16 FF）、死 `r3/r4_scale_exponent`（18 FF）、32-bit `anchor_work`、无门控 `scale_mag/coeff`（32 FF 在 Q/MXFP4 翻转）、无门控 S5 全宽 U31 幅值及冗余 10-bit `out_z` 减法器~~ → 锁定 `LOCAL_W=27`（`MAG_W=30`）；移除 `ARCHITECTURE_V19`、`out_z` 与 `r3/r4_scale_exponent`；将 4-bit datatype 压缩为 **2-bit 模式码 `MODE_Q / MODE_MXFP4 / MODE_SCALED_E`**（-8 FF）；`scale_mag` / 4×4 乘法 / `scale_coeff` **仅 `NVFP4/HiF4` 使能**，`r2_prod_exp_max` **仅 `Q` 使能**；S5 采用无加法器 `dp_lzd(W=30)` 与 **3 段幅值门控**（高 14b 常开、中 8b 仅 `~MXFP4`、低 8b + `special[2:0]` 仅 `Q`）；与两 lane 合计单组永久消除 **98 个死 FF**。

## 1. S1–S5 流水与精细门控

| 阶段 | v2.0 计算电路 | 门控与寄存器优化 |
| --- | --- | --- |
| **S1** | 2× `dp_scale_unpack`（单 8b 减法器共享）；编码 2b `mode` | `mode`(2b) + `scale_exp`(16b) + `scale_nan`(1b) 打包；`scale_mag`(8b) **仅 `MODE_SCALED_E` 使能** |
| **S2** | 9b 有符号 `scale_exp_sum`；两 lane Q 公共 MAX；隔离型 4×4 `u_scale_pair_mul` | `r2_prod_exp_max`(6b) **仅 `MODE_Q` 使能**；`r2_scale_coeff`(8b) **仅 `MODE_SCALED_E` 使能** |
| **S3** | 10b `msb_exp = (is_q ? prod_exp_max : 0) + scale_exp_sum + offset(Q / MX=9 / SCALED=11)` | `r3_mode` + `r3_msb_exp` + `r3_scale_nan` 打包；`r3_scale_coeff` 门控（彻底移除 `r3/r4_scale_exponent`） |
| **S4** | 旁带延迟对齐 | `r4_mode` + `r4_msb_exp` + `r4_scale_nan` 打包；`r4_scale_coeff` 门控 |
| **S5** | 两 lane S30 求和为 S31 + abs；隔离型 14×8 `dp_scale_multiply`（`MODE_SCALED_E`）；无加法器 `dp_lzd(W=30)`；特殊值归约（`r4_scale_nan & Inf → Invalid`，与 `dp_group` 一致）；`norm_exp = msb_exp - leading_zeros` | **3 段幅值门控**：`r5_mag_hi`(14b) 常开、`r5_mag_mid`(8b) `~MXFP4` 使能、`r5_mag_lo`(8b)+`special[2:0]` 仅 `MODE_Q` 使能，读侧清零掩码 |

## 2. S5 输出格式与统一接口（默认 `LOCAL_W = 27`，`MAG_W = 30`）

| 精度 | `out_magnitude`（U30）格式 | 活跃 FF 段 |
| --- | --- | --- |
| MXFP8 / MXFP6 | I5F25 | 高 14b + 中 8b + 低 8b（30 FF） |
| MXFP4 | I10F20 | 仅高 14b（14 FF，中/低 16 FF 门控关闭） |
| NVFP4 / HiF4 | I12F18 | 高 14b + 中 8b（22 FF，低 8 FF 门控关闭） |

输出端口 `{out_valid, out_negative, out_magnitude, out_anchor, out_compare_exp, out_special}` 与 `dp_group`、`dp_group_q`、`dp_group_e` 完全一致。

## 3. 验证状态

- Verilator 5.050 `-Wall` lint：0 error / 0 warning（`dp_group_qe`、`dp_top_q32e64`）。
- 70,000 周期混合随机/边界等价仿真：65,562 笔 Q+E 混切请求与 `dp_group` v2.0 全部 6 个输出端口 **100% bit-exact（0 mismatch）**。
