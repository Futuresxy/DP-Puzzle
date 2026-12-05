# Q32E64 1.20 GHz 面积优化与功耗

本轮采用当前 Q32E64 冻结 RTL `DP_verilog_q32e64_6b4b23590bad5f85`，保持乘法器复用、L8、II=1。DC 使用 N12 BWP6T 120a、TT、0.7 V、85 °C、1.20 GHz、ICG 和 25% LVT 预算。功耗复用 `dataset_power_multik_v1` 的 1,024 笔 Qwen3-8B 非零 C 输入，比较 MXFP8 E4M3（K=32）和 MXFP4 E2M1（K=64）的稳态 512 周期。 [既有高频结果](../2026-12-05-v1/README.md) · [共享负载清单](../../../../test/testdata_arch/data/dataset_power_multik_v1/manifest.json)

## 历史基线

2026-12-04 的 `dc_dp_top_q32e64_12041726` 使用同一 RTL，在 1.20 GHz 通过综合门禁，面积为 10,218.811 µm²。原网表已按产物保留范围清理。面积和时序摘要可用 `git show d5dfd48:hw/dc_syn/records/dp_top_q32e64_n12_frequency_20261204.md` 查阅。 [产物清理记录](../../../dc_syn/maintenance/paper_experiment_layout_20261205.json)

9,762.988078 µm² 来自 2026-11-17 的展开版 `dc_dp_top_q32e64_11171832`，目标频率为 1.00 GHz，冻结 RTL 为 `DP_verilog_q32e64_6455ceecc6a380b9`。该网表测得 MXFP8 E4M3 与 MXFP4 E2M1 总功耗 12.306681 和 9.258196 mW。旧绘图表引用的 12.236951 和 9.189959 mW 是动态功耗。可用 `git show ec27c3b:hw/power/records/q32e64_expanded_20261117.md` 查阅功耗原记录。

## 综合候选

| 面积优化策略 | 配置与原始运行 |
| --- | --- |
| 展开部分组合层级并启用面积恢复 | [配置](constraints.json) · [dc_dp_top_q32e64_12052034](../../../dc_syn/runs/dp_high_frequency/2026-12-05-v2/dc_dp_top_q32e64_12052034) |
| 进一步展开 lane、解包、乘法和压缩模块，保留四个 QE Group 边界 | [配置](constraints-lane-expanded.json) · [dc_dp_top_q32e64_12052036](../../../dc_syn/runs/dp_high_frequency/2026-12-05-v2/dc_dp_top_q32e64_12052036) |
| 在 lane 展开网表的两个 S1 D 引脚各插入一个非反相缓冲 | [dc_dp_top_q32e64_12052046](../../../dc_syn/runs/dp_high_frequency/2026-12-05-v2/dc_dp_top_q32e64_12052046) |

| 策略 | 面积（µm²） | Setup（ps） | Hold（ps） | LVT | 全门禁 |
| --- | ---: | ---: | ---: | ---: | --- |
| 组合层级展开 | 9,917.01 | +0.001013 | +0.000104 | 18.16% | 通过 |
| Lane 展开 | 9,294.96 | +0.001371 | −2.538979 | 19.43% | 剩两条 hold 违例 |
| Lane 展开及 S1 hold 修复 | **9,301.56** | **+0.001371** | **+1.003280** | **19.54%** | **通过** |

选定网表比历史 1.20 GHz 通过点少 917.25 µm²（8.98%），比保留的 1.30 GHz 通过点少 1,343.95 µm²（12.62%）。数据适用于综合后、CTS 与布线前。 [映射 Verilog](../../../dc_syn/runs/dp_high_frequency/2026-12-05-v2/dc_dp_top_q32e64_12052046/netlist/dp_top_q32e64_mapped.v) · [DDC](../../../dc_syn/runs/dp_high_frequency/2026-12-05-v2/dc_dp_top_q32e64_12052046/netlist/dp_top_q32e64.ddc) · [SDC](../../../dc_syn/runs/dp_high_frequency/2026-12-05-v2/dc_dp_top_q32e64_12052046/netlist/dp_top_q32e64.sdc) · [面积报告](../../../dc_syn/runs/dp_high_frequency/2026-12-05-v2/dc_dp_top_q32e64_12052046/reports/area.rpt) · [Setup](../../../dc_syn/runs/dp_high_frequency/2026-12-05-v2/dc_dp_top_q32e64_12052046/reports/timing_setup.rpt) · [Hold](../../../dc_syn/runs/dp_high_frequency/2026-12-05-v2/dc_dp_top_q32e64_12052046/reports/timing_hold.rpt)

## 功耗结果

| 精度 | K | 动态（mW） | 漏电（mW） | 总功耗（mW） | pJ/MAC | TFLOPS/mm² | TFLOPS/W |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| MXFP8 E4M3 | 32 | 14.396750 | 0.089998 | **14.486748** | 0.377259 | 8.257 | 5.301 |
| MXFP4 E2M1 | 64 | 10.662977 | 0.089064 | **10.752026** | 0.140000 | 16.513 | 14.286 |

两点通过 1,024 笔负载的门级逐比特检查，稳态活动窗为 426.667008 ns。SAIF 的网、端口与引脚显式注释率均为 100%，真实功耗引脚无 X/Z。面效与能效使用仿真的实际频率，吞吐按 2 FLOP/MAC 计算。 [主数据 CSV](../2026-12-05-v1/data.csv) · [三种精度汇总](../2026-12-05-v1/report.md) · [功耗批次](../../../power/runs/dp_high_frequency/2026-12-05-v2/power_q32e64_n12_1200mhz_20261205_lane_expanded/README.md)

| 精度 | 原始功耗报告 | 门级活动与审计 |
| --- | --- | --- |
| MXFP8 E4M3 | [Power Compiler](../../../power/runs/dp_high_frequency/2026-12-05-v2/power_q32e64_n12_1200mhz_20261205_lane_expanded/dp_top_q32e64__mxfp8_e4m3/power.rpt) | [SAIF](../../../power/runs/dp_high_frequency/2026-12-05-v2/power_q32e64_n12_1200mhz_20261205_lane_expanded/dp_top_q32e64__mxfp8_e4m3/activity.saif.gz) · [审计](../../../power/runs/dp_high_frequency/2026-12-05-v2/power_q32e64_n12_1200mhz_20261205_lane_expanded/dp_top_q32e64__mxfp8_e4m3/power_audit.json) |
| MXFP4 E2M1 | [Power Compiler](../../../power/runs/dp_high_frequency/2026-12-05-v2/power_q32e64_n12_1200mhz_20261205_lane_expanded/dp_top_q32e64__mxfp4_e2m1/power.rpt) | [SAIF](../../../power/runs/dp_high_frequency/2026-12-05-v2/power_q32e64_n12_1200mhz_20261205_lane_expanded/dp_top_q32e64__mxfp4_e2m1/activity.saif.gz) · [审计](../../../power/runs/dp_high_frequency/2026-12-05-v2/power_q32e64_n12_1200mhz_20261205_lane_expanded/dp_top_q32e64__mxfp4_e2m1/power_audit.json) |
