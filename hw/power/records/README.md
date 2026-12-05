# 功耗实验记录与最新结果

**最新 1.00 GHz 基线**包含 14 种现行配比与 37 个非零 C 功耗点。各行使用同工况实测面积，功耗按原生 K 记录。 [面积与总功耗汇总](latest_14_dp_n12_1000mhz_20261204.md) · [逐点 CSV](latest_14_dp_n12_1000mhz_20261204.csv) · [完整 JSON](latest_14_dp_n12_1000mhz_20261204.json)

每种配比一行的宽表同时提供三种精度的动态、静态、总功耗与 pJ/MAC。 [绘图宽表](../../../figure/DP_area_power/latest14_area_power_20261204.csv)

当前 37 个功耗点的原始产物均已保留并复核。历史功耗只保留数值记录及索引。 [清理与保留明细](../../dc_syn/maintenance/current_14_artifacts_cleanup_20261204.json)

## 2026-12-05 · 基础 dp_top 1.20 GHz 与 Q32E64 1.30 GHz

在两份通过时序的高频网表上重测五个兼容精度点，使用与 1.00 GHz 基线逐字节相同的非零 C 负载。数据包括面积、动态与静态功耗、总功耗、pJ/MAC、TFLOPS/mm² 和 TFLOPS/W。 [高频功耗报告](dp_top_q32e64_n12_high_frequency_power_20261205.md) · [绘图 CSV](dp_top_q32e64_n12_high_frequency_power_20261205.csv) · [来源 JSON](dp_top_q32e64_n12_high_frequency_power_20261205.json)

## 2026-12-04 · 独立 Q32 · 1.00 GHz 非零 C 功耗

MXFP8 E4M3 K=32 总功耗 **11.020973 mW**，动态 **10.995709 mW**，静态 **0.025267 mW**。工况与 13 种配比批次一致。 [功耗与面积](q32_n12_1000mhz_nonzero_c_20261204.md) · [CSV](q32_n12_1000mhz_nonzero_c_20261204.csv) · [JSON](q32_n12_1000mhz_nonzero_c_20261204.json) · [综合与网表](../../dc_syn/records/q32_n12_1000mhz_20261204.md)

## 2026-12-04 · DP v2.0 · 1.00 GHz 非零 C 功耗

13 种配比、36 个兼容精度点通过门级回放与 VCS 原生 SAIF 审计。工况为 N12 TT、0.7 V、85 °C，ICG 开启。采用 Qwen3-8B 新负载，1,024 笔 C 均非零，采集 512 ns 稳态窗口。 [面积、动态/静态/总功耗](v20_n12_1000mhz_nonzero_c_20261204.md) · [CSV](v20_n12_1000mhz_nonzero_c_20261204.csv) · [JSON 与来源](v20_n12_1000mhz_nonzero_c_20261204.json) · [网表与时序](../../dc_syn/records/dp_v20_n12_1000mhz_20261204.md)

## 2026-11-12 扩展批次

[前三种九点完整汇总](first_three_expansions_20261112.md) · [相对 v1.9 基线](first_three_vs_v19_baseline_20261112.md)。两者均保留 JSON/CSV，基线引用原测量而未重测。

Q64E64 三点已全部通过：[动态/静态/总功耗](q64e64_20261112.md) · [CSV](q64e64_20261112.csv) · [JSON与来源](q64e64_20261112.json)。BF16 K16、MXFP8 E4M3 K64、MXFP4 K64 总功耗分别为 **15.943218 / 26.908993 / 11.682611 mW**。

E192 三点已全部通过：[动态/静态/总功耗](e192_qwen8b_20261112.md) · [CSV](e192_qwen8b_20261112.csv) · [JSON与来源](e192_qwen8b_20261112.json)。BF16 K16、MXFP8 E4M3 K32、MXFP4 K192 总功耗分别为 **15.821221 / 16.549736 / 23.463076 mW**。

E256 三点已全部通过：[动态/静态/总功耗](e256_power_20261112.md) · [CSV](e256_power_20261112.csv) · [JSON与来源](e256_power_20261112.json)。BF16 K16、MXFP8 E4M3 K32、MXFP4 K256 总功耗分别为 **16.063122 / 16.635698 / 29.381828 mW**。

T8H16Q96E192/T8H16Q128E256 的现用实测见页首 14 配比基线。历史扩展负载另有导入清单。 [历史负载](../workloads/petile_extended/README.md)

## 原六架构历史结果

[历史动态/静态/总功耗](latest_six_retained.md) · [CSV](latest_six_retained.csv) · [JSON与来源](latest_six_retained.json) · [DC记录入口](../../dc_syn/records/README.md) · [七类总功耗图](../../../paper/data/H16Q32E64_power/README.md)

工况：N12 TT / 0.7 V / 85°C，1 GHz，ICG 开启。Qwen3-8B MLP down_proj，1024 笔独立请求，512 ns 稳态活动窗口；VCS native gate-level SAIF + Power Compiler。以下为总功耗 mW；不支持的精度用 —，不是零功耗。

| 架构 | BF16 mW | MXFP8 E4M3 mW | MXFP4 E2M1 mW | 工作目录 |
|---|---:|---:|---:|---|
| T8H16Q32E64 | 15.328264 | 16.001999 | 11.196534 | [power_baseline_v18_repaired_1109](../runs/power_baseline_v18_repaired_1109/) |
| T8H16Q32E96 | 15.637100 | 16.354448 | 14.417467 | [power_v19_t8h16q32e96_1110](../runs/power_v19_t8h16q32e96_1110/) |
| T8H16Q32E128 | 15.893229 | 16.619942 | 17.594673 | [power_v19_t8h16q32e128_1110](../runs/power_v19_t8h16q32e128_1110/) |
| T8H16Q64E128 opt | 15.744144 | 28.788990 | 20.563437 | [power_v19_t8h16q64e128_opt_1110](../runs/power_v19_t8h16q64e128_opt_1110/) |
| E64 | — | — | 7.036236 | [power_e64_fresh_saif_1109](../runs/power_e64_fresh_saif_1109/) |
| Q32E64 | — | 13.580442 | 10.217557 | [power_v19_q32e64_1110](../runs/power_v19_q32e64_1110/) |

表中工作目录、`v19_reference_1109` 和七类统计的原始运行产物已于 2026-12-04 清理，原有数值、对照与论文文件继续保存。

## 历史数值与对比

2026-11-10 按用户要求删除旧实验大产物，保留本目录历史 MD/JSON/CSV。旧报告中的运行目录可能已不存在；其数值作为历史记录，不能当作仍有完整本地证据的现用输入。

| 实验 | 记录 | 原始产物状态 |
|---|---|---|
| 原六架构 15 点 | [历史完整报告](latest_six_retained.md) | 保留数值，原始运行已清理 |
| v1.9 与旧门控批次比较 | [原对照报告](v19_six_architectures_20261110.md) | 保留数值，原始运行已清理 |
| baseline v1.8 电气修复后功耗 | [记录](baseline_v18_repaired_1109.md) | 保留数值，原始运行已清理 |
| E64 新 SAIF | [记录](e64_fresh_saif_1109.md) | 保留数值，原始运行已清理 |
| 旧门控六架构 | [记录](current_six_precision_gated.md) | 旧运行大产物已清理 |
| 原六架构基线 | [记录](power_qwen8b_six_1108.md) | 旧运行大产物已清理 |
| baseline / QE 门控实验 | [baseline](precision_register_gating_1108.md)、[QE](qe_precision_register_gating_1108.md) | 旧运行大产物已清理 |
| baseline 与 E64 lane 诊断 | [记录](gated_vs_e64_lane_1108.md) | 旧运行大产物已清理 |

总设计分析：[v1.9 交付报告](v19_design_report_20261110.md)。清理明细：[维护回执](../../dc_syn/maintenance/latest_six_artifacts_cleanup_20261110.json)。

## 复核与后续记录

[最新 14 配比 JSON](latest_14_dp_n12_1000mhz_20261204.json) 固定现用原始报告、DC run、验证回执与 SAIF。旧六架构的计划作为历史索引保存。 [历史计划](../plans/latest_six_retained.json)

每次新实验增加带日期/版本的 MD、JSON、CSV，记录目的、绑定 DC/export ID、负载/窗口/频率/PVT、SAIF 审计、动态/静态/总功耗和与上一版对比；更新本页当前链接。保持旧数值不变，清理原始产物时记录状态。功耗是综合后、CTS/布线前测量，不包含阵列互连/SRAM和真实布线毛刺。
