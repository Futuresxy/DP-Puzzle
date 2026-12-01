> 功能：定义 E16 专用 group v2.0 单 bit 模式压缩、22-FF 门控输出幅值与无 `out_z` 统一接口；范围：E-only 及混合 DP 的 E 扩展前端；版本：v2.0；修改时间：2026-12-02 02:27:00 +0800；对应代码：[dp_group_e.v](../../../verilog/group/dp_group_e.v)、[dp_lane_e.v](../../../verilog/lane/dp_lane_e.v)、[dp_scale_unpack.v](../../../verilog/unpack/dp_scale_unpack.v)、[dp_lzd.v](../../../verilog/arithmetic/dp_lzd.v)。

# E16 专用 group（v2.0）

包含两条 [E8 lane](../lane/dp_lane_E.md)，支持 MXFP4 / NVFP4 / HiF4，输出端口与 [dp_group](README.md) **1:1 对齐**（L=5 / II=1）。

`v1.9 → v2.0`：~~`ARCHITECTURE_V19` 兼容开关、4-bit `type_s1..s4`（16 FF）、无门控 `scale_mag/coeff`（32 FF 在 MXFP4 翻转）、32-bit `anchor_work` 加法器、全宽 31-FF `out_magnitude`（8 个恒零死 FF）、4-FF `out_special`（3 个死 FF）及冗余 10-bit `out_z` 减法器~~ → 移除 `ARCHITECTURE_V19` 与 `out_z`；压缩 4-bit datatype 为 **1-bit `is_scaled_e`**（-12 FF）；仅在 `NVFP4/HiF4` 使能 scale 幅值、4×4 乘法器与 S2–S4 系数寄存器；改 10-bit `msb_exp`；保留窄 U22 无加法器 `dp_lzd`；**S5 `out_magnitude` 缩至 22 FF**（14 高位常开 + 8 中位按 `is_scaled_e` 门控，底 8 位硬连线 `0`，-8 死 FF）；`out_special` 缩至 **1 FF (`r5_nan`)**（-3 死 FF）。

## 1. S1–S5 流水与门控

| 阶段 | v2.0 计算电路 | 寄存与门控策略 |
| --- | --- | --- |
| **S1** | 2× `dp_scale_unpack`（各共享单 8b 减法器，输出无偏 S8 指数与 U4 幅值） | `is_scaled_e`(1b) + `scale_exp`(16b) + `scale_nan`(1b) 打包常开；`scale_a/b_mag`(8b) **仅 `NVFP4/HiF4` 使能** |
| **S2** | 9b 有符号 `scale_exp_sum`；隔离型 4×4 `u_scale_pair_mul` | `scale_coeff`(8b) **仅 `NVFP4/HiF4` 使能** |
| **S3** | 10b `msb_exp = scale_exp_sum + (is_scaled_e ? 11 : 9)` | `r3_msb_exp` + `r3_is_scaled_e` + `r3_scale_nan` 打包；`r3_scale_coeff` 门控 |
| **S4** | 两 lane S14 相加为 S15，取 U14 幅值与独立符号（含全负零规则） | `r4_mag14` + `r4_negative` + `r4_msb_exp` 打包；`r4_scale_coeff` 门控 |
| **S5** | 隔离型 14×8 `dp_scale_multiply`（NV/HiF）或 MX 旁路 `{r4_mag14, 8'b0}`；窄 U22 无加法器 `dp_lzd`；`norm_exp = r4_msb_exp - leading_zeros` | **`r5_mag_hi14`(14 FF) 常开 + `r5_mag_lo8`(8 FF) 仅 `NVFP4/HiF4` 使能 + 低 `MAG_W-22` 位硬连线 `0`**；`r5_nan`(1 FF) 拼 `out_special = {r5_nan, 3'b000}` |

## 2. U22 内部容器与 U30 统一接口（默认 `LOCAL_W = 27`，`MAG_W = 30`）

| 模式 | `mag22` 格式 | `out_magnitude`（U30） | `out_anchor`（`msb_exp`） |
| --- | --- | --- | --- |
| MXFP4 | I10F12（低 8 位恒 0） | `{r5_mag_hi14, 16'b0}`（I10F20） | `alpha_scale + 9` |
| NVFP4 / HiF4 | I12F10 | `{r5_mag_hi14, r5_mag_lo8, 8'b0}`（I12F18） | `alpha_scale + 11` |

| S5 输出端口（与 `dp_group` 1:1 对齐） | 默认宽度 | 定义 |
| --- | --- | --- |
| `out_valid` | 1 | L=5 / II=1 |
| `out_negative` | 1 | 独立符号（含全负零规则） |
| `out_magnitude` | U30 | 未归一化幅值（仅 22 个物理 FF，低 8 位恒零） |
| `out_anchor` | S10 | 容器顶位指数 `msb_exp`（驱动 S6 双向移位 `A_raw - E_max`） |
| `out_compare_exp` | S10 | 有效有限非零时为 `msb_exp - lzd22`；其余置 0 |
| `out_special` | 4 | `{r5_nan, 3'b000}`（仅 1 个物理 FF） |

## 3. 验证状态

- Verilator 5.050 `-Wall` lint：0 error / 0 warning（`dp_group_e`、`dp_top_e`、`dp_top_e64`）。
- 70,000 周期混合随机/边界等价仿真：27,479 笔 E 请求与 `dp_group` v2.0 全部 6 个输出端口 **100% bit-exact（0 mismatch）**。
