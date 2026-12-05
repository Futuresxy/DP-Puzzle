# 最新 14 种 DP 面积与功耗 · N12 TT 1.00 GHz · 2026-12-04

14 种配比均通过 setup、hold、电气和 25% LVT 门禁。37 个兼容点通过门级逐位比对和功耗审计。
面积采用综合标准单元面积。功耗采用 1,024 笔 Qwen3-8B 非零 FP32 C 的 512 ns 稳态 VCS 原生 SAIF。工况为 TSMC N12 BWP6T 120a、TT、0.7 V、85 °C、1.00 GHz，ICG 开启，L8、II=1。计算核心保留 `274e5a8` 的乘法器复用。结果对应综合后、CTS 与布线前。

表中功耗均为总功耗，括号内为原生 K。空白格式用「—」表示。CSV 逐点列出动态、静态、总功耗与 pJ/MAC，JSON 记录时序、映射、回执和 SAIF。

| 配比 | 面积（µm²） | BF16（mW） | MXFP8 E4M3（mW） | MXFP4 E2M1（mW） | DC |
| --- | ---: | ---: | ---: | ---: | --- |
| T8H16Q32E64 | 13,843.46 | 12.623518 (K16) | 13.932665 (K32) | 10.276759 (K64) | [dc_dp_top_12041319](../../../dc_syn/runs/dp_ratios_1ghz/2026-12-04-v1/dc_dp_top_12041319/README.md) |
| E64 | 4,951.39 | — | — | 6.488557 (K64) | [dc_dp_top_e64_12041319](../../../dc_syn/runs/dp_ratios_1ghz/2026-12-04-v1/dc_dp_top_e64_12041319/README.md) |
| Q32E64 | 9,547.22 | — | 12.264980 (K32) | 8.907604 (K64) | [dc_dp_top_q32e64_12041319](../../../dc_syn/runs/dp_ratios_1ghz/2026-12-04-v1/dc_dp_top_q32e64_12041319/README.md) |
| Q32 | 6,761.26 | — | 11.020973 (K32) | — | [dc_dp_top_q32_12041656](../../../dc_syn/runs/dp_ratios_1ghz/2026-12-04-v1/dc_dp_top_q32_12041656/README.md) |
| T8H16Q32E96 | 16,209.03 | 12.834078 (K16) | 14.158500 (K32) | 13.223391 (K96) | [dc_dp_top_t8h16q32e96_12041319](../../../dc_syn/runs/dp_ratios_1ghz/2026-12-04-v1/dc_dp_top_t8h16q32e96_12041319/README.md) |
| T8H16Q32E128 | 18,366.27 | 12.802409 (K16) | 14.119485 (K32) | 15.911198 (K128) | [dc_dp_top_t8h16q32e128_12041316](../../../dc_syn/runs/dp_ratios_1ghz/2026-12-04-v1/dc_dp_top_t8h16q32e128_12041316/README.md) |
| T8H16Q64E64 | 20,110.53 | 12.915798 (K16) | 24.291857 (K64) | 10.581773 (K64) | [dc_dp_top_t8h16q64e64_12041319](../../../dc_syn/runs/dp_ratios_1ghz/2026-12-04-v1/dc_dp_top_t8h16q64e64_12041319/README.md) |
| T8H16Q96E64 | 26,632.18 | 13.237010 (K16) | 35.037891 (K96) | 10.925053 (K64) | [dc_dp_top_t8h16q96e64_12041305](../../../dc_syn/runs/dp_ratios_1ghz/2026-12-04-v1/dc_dp_top_t8h16q96e64_12041305/README.md) |
| T8H16Q128E64 | 33,836.62 | 13.822160 (K16) | 46.213943 (K128) | 11.490824 (K64) | [dc_dp_top_t8h16q128e64_12041407](../../../dc_syn/runs/dp_ratios_1ghz/2026-12-04-v1/dc_dp_top_t8h16q128e64_12041407/README.md) |
| T8H16Q64E128 | 23,209.02 | 12.910053 (K16) | 25.387613 (K64) | 18.360289 (K128) | [dc_dp_top_t8h16q64e128_12041337](../../../dc_syn/runs/dp_ratios_1ghz/2026-12-04-v1/dc_dp_top_t8h16q64e128_12041337/README.md) |
| T8H16Q32E192 | 22,829.62 | 13.079437 (K16) | 14.433264 (K32) | 22.004759 (K192) | [dc_dp_top_t8h16q32e192_12041329](../../../dc_syn/runs/dp_ratios_1ghz/2026-12-04-v1/dc_dp_top_t8h16q32e192_12041329/README.md) |
| T8H16Q32E256 | 28,300.79 | 13.553599 (K16) | 14.898836 (K32) | 28.219055 (K256) | [dc_dp_top_t8h16q32e256_12041339](../../../dc_syn/runs/dp_ratios_1ghz/2026-12-04-v1/dc_dp_top_t8h16q32e256_12041339/README.md) |
| T8H16Q96E192 | 32,629.14 | 13.320917 (K16) | 37.230892 (K96) | 26.914564 (K192) | [dc_dp_top_t8h16q96e192_12041406](../../../dc_syn/runs/dp_ratios_1ghz/2026-12-04-v1/dc_dp_top_t8h16q96e192_12041406/README.md) |
| T8H16Q128E256 | 40,910.49 | 13.666592 (K16) | 48.634590 (K128) | 35.250481 (K256) | [dc_dp_top_t8h16q128e256_12041354](../../../dc_syn/runs/dp_ratios_1ghz/2026-12-04-v1/dc_dp_top_t8h16q128e256_12041354/README.md) |

Q32 采用四个 Q 组，Q32、E64、Q32E64 分别覆盖各自支持的目标精度。T8H16Q128E256 测量前使用 128 拍合法零数据预热，其稳态窗口保持 512 ns。

[逐点 CSV](measurements.csv) · [完整 JSON](data.json) · [原 13 配比功耗](sources/v20_n12_1000mhz_nonzero_c_20261204.md) · [Q32 实测](sources/q32_n12_1000mhz_nonzero_c_20261204.md)
