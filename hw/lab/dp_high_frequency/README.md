# 单 DP 高频 PPA 与面效、能效

基础 `dp_top` 在 1.20 GHz 测三种精度，独立 Q32E64 在 1.30 GHz 测 MXFP8 E4M3 与 MXFP4 E2M1。两份网表均通过综合后时序、电气与 LVT 门禁。N12 TT、0.7 V、85 °C，ICG 开启。五个点以与 1.00 GHz 基线相同的非零 C 输入重新采集 512 周期 SAIF。

CSV 每个精度一行，含面积、动态与静态功耗、总功耗、pJ/MAC、TFLOPS/mm² 和 TFLOPS/W。峰值吞吐按每个 MAC 两次浮点运算计，面效和能效分别使用单 DP 综合面积与实测总功耗。 [绘图 CSV](data.csv) · [正式记录](../../power/records/dp_top_q32e64_n12_high_frequency_power_20261205.md) · [来源 JSON](../../power/records/dp_top_q32e64_n12_high_frequency_power_20261205.json) · [高频 DC 记录](../../dc_syn/records/dp_top_q32e64_n12_frequency_20261204.md)

## Design Compiler 原始产物

| 设计与频率 | DC run | 映射产物与约束 | 原始面积 | 原始时序 | 输入与回执 |
| --- | --- | --- | --- | --- | --- |
| dp_top · 1.20 GHz | [dc_dp_top_12041740](../../dc_syn/runs/dc_dp_top_12041740/README.md) | [Verilog](../../dc_syn/runs/dc_dp_top_12041740/netlist/dp_top_mapped.v) · [DDC](../../dc_syn/runs/dc_dp_top_12041740/netlist/dp_top.ddc) · [SDC](../../dc_syn/runs/dc_dp_top_12041740/netlist/dp_top.sdc) | [总面积](../../dc_syn/runs/dc_dp_top_12041740/reports/area.rpt) · [层级](../../dc_syn/runs/dc_dp_top_12041740/reports/area_hierarchy.rpt) | [Setup](../../dc_syn/runs/dc_dp_top_12041740/reports/timing_setup.rpt) · [Hold](../../dc_syn/runs/dc_dp_top_12041740/reports/timing_hold.rpt) · [全报告](../../dc_syn/runs/dc_dp_top_12041740/reports/) | [DC 输入](../../dc_syn/runs/dc_dp_top_12041740/inputs/resolved.json) · [冻结 RTL](../../rtl/DP_verilog_9b5d13ef410fddbf/manifest.json) · [验证](../../../test/runs/dp_top_eval/v20_n12_1000mhz_nonzero_c_20261204/t8h16q32e64/) |
| 独立 Q32E64 · 1.30 GHz | [dc_dp_top_q32e64_12041735](../../dc_syn/runs/dc_dp_top_q32e64_12041735/README.md) | [Verilog](../../dc_syn/runs/dc_dp_top_q32e64_12041735/netlist/dp_top_q32e64_mapped.v) · [DDC](../../dc_syn/runs/dc_dp_top_q32e64_12041735/netlist/dp_top_q32e64.ddc) · [SDC](../../dc_syn/runs/dc_dp_top_q32e64_12041735/netlist/dp_top_q32e64.sdc) | [总面积](../../dc_syn/runs/dc_dp_top_q32e64_12041735/reports/area.rpt) · [层级](../../dc_syn/runs/dc_dp_top_q32e64_12041735/reports/area_hierarchy.rpt) | [Setup](../../dc_syn/runs/dc_dp_top_q32e64_12041735/reports/timing_setup.rpt) · [Hold](../../dc_syn/runs/dc_dp_top_q32e64_12041735/reports/timing_hold.rpt) · [全报告](../../dc_syn/runs/dc_dp_top_q32e64_12041735/reports/) | [DC 输入](../../dc_syn/runs/dc_dp_top_q32e64_12041735/inputs/resolved.json) · [冻结 RTL](../../rtl/DP_verilog_q32e64_6b4b23590bad5f85/manifest.json) · [验证](../../../test/runs/dp_top_eval/v20_n12_1000mhz_nonzero_c_20261204/q32e64/) |

修复前序运行保留源 DDC、对应约束和报告。

[dc_dp_top_12041738](../../dc_syn/runs/dc_dp_top_12041738/) · [dc_dp_top_12041722](../../dc_syn/runs/dc_dp_top_12041722/)

## Power Compiler 原始产物

点目录含层级功耗、审计 JSON 和 VCS 回放日志。基线审计定位同负载、同精度的 1.00 GHz 结果。 [共同频率实验](../dp_ratios_1ghz/README.md) · [共享负载清单](../../../test/testdata_arch/data/dataset_power_multik_v1/manifest.json)

| 顶层 | 精度 | 高频原始文件 | 功耗批次 | 1.00 GHz 基线 |
| --- | --- | --- | --- | --- |
| dp_top | BF16 | [功耗](../../power/runs/power_dp_top_n12_1200mhz_20261205_primed/dp_top__bf16/power.rpt) · [SAIF](../../power/runs/power_dp_top_n12_1200mhz_20261205_primed/dp_top__bf16/activity.saif.gz) · [点目录](../../power/runs/power_dp_top_n12_1200mhz_20261205_primed/dp_top__bf16/) | [power_dp_top_n12_1200mhz_20261205_primed](../../power/runs/power_dp_top_n12_1200mhz_20261205_primed/README.md) | [审计](../../power/runs/power_v20_n12_nonzero_20261204_t8h16q32e64/dp_top__bf16/power_audit.json) |
| dp_top | MXFP8 E4M3 | [功耗](../../power/runs/power_dp_top_n12_1200mhz_20261205_primed/dp_top__mxfp8_e4m3/power.rpt) · [SAIF](../../power/runs/power_dp_top_n12_1200mhz_20261205_primed/dp_top__mxfp8_e4m3/activity.saif.gz) · [点目录](../../power/runs/power_dp_top_n12_1200mhz_20261205_primed/dp_top__mxfp8_e4m3/) | [power_dp_top_n12_1200mhz_20261205_primed](../../power/runs/power_dp_top_n12_1200mhz_20261205_primed/README.md) | [审计](../../power/runs/power_v20_n12_nonzero_20261204_t8h16q32e64/dp_top__mxfp8_e4m3/power_audit.json) |
| dp_top | MXFP4 E2M1 | [功耗](../../power/runs/power_dp_top_n12_1200mhz_20261205_primed/dp_top__mxfp4_e2m1/power.rpt) · [SAIF](../../power/runs/power_dp_top_n12_1200mhz_20261205_primed/dp_top__mxfp4_e2m1/activity.saif.gz) · [点目录](../../power/runs/power_dp_top_n12_1200mhz_20261205_primed/dp_top__mxfp4_e2m1/) | [power_dp_top_n12_1200mhz_20261205_primed](../../power/runs/power_dp_top_n12_1200mhz_20261205_primed/README.md) | [审计](../../power/runs/power_v20_n12_nonzero_20261204_t8h16q32e64/dp_top__mxfp4_e2m1/power_audit.json) |
| dp_top_q32e64 | MXFP8 E4M3 | [功耗](../../power/runs/power_q32e64_n12_1300mhz_20261205_primed/dp_top_q32e64__mxfp8_e4m3/power.rpt) · [SAIF](../../power/runs/power_q32e64_n12_1300mhz_20261205_primed/dp_top_q32e64__mxfp8_e4m3/activity.saif.gz) · [点目录](../../power/runs/power_q32e64_n12_1300mhz_20261205_primed/dp_top_q32e64__mxfp8_e4m3/) | [power_q32e64_n12_1300mhz_20261205_primed](../../power/runs/power_q32e64_n12_1300mhz_20261205_primed/README.md) | [审计](../../power/runs/power_v20_n12_nonzero_20261204_q32e64_window/dp_top_q32e64__mxfp8_e4m3/power_audit.json) |
| dp_top_q32e64 | MXFP4 E2M1 | [功耗](../../power/runs/power_q32e64_n12_1300mhz_20261205_primed/dp_top_q32e64__mxfp4_e2m1/power.rpt) · [SAIF](../../power/runs/power_q32e64_n12_1300mhz_20261205_primed/dp_top_q32e64__mxfp4_e2m1/activity.saif.gz) · [点目录](../../power/runs/power_q32e64_n12_1300mhz_20261205_primed/dp_top_q32e64__mxfp4_e2m1/) | [power_q32e64_n12_1300mhz_20261205_primed](../../power/runs/power_q32e64_n12_1300mhz_20261205_primed/README.md) | [审计](../../power/runs/power_v20_n12_nonzero_20261204_q32e64_window/dp_top_q32e64__mxfp4_e2m1/power_audit.json) |
