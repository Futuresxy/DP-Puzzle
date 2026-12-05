# dp_top 功能面积拆解

对 N12 TT 1.20 GHz 通过版 `dc_dp_top_12041740` 按叶单元功能统计。整单元口径将专用输出寄存器计入产生数据的功能，共享控制、转发寄存器和 ICG 归入 Others。纯组合口径使用同一网表的组合叶单元。六类包含解包、复用尾数乘法、移位对齐、累加缩放、FP32 输出和 Others。

CSV 每个功能一行。`total_um2` 与 `total_percent` 绘制整单元面积，`logic_um2` 与 `logic_percent` 绘制纯组合面积。两种分母分别为约 14,276.65 与 10,925.24 µm²。 [绘图 CSV](data.csv) · [正式记录](report.md) · [来源 JSON](breakdown.json) · [细分类 CSV](breakdown_detail.csv) · [寄存器归属 JSON](data.json) · [六类环图](../../../../figure/H16Q32E64_area/out/dp_top_1200mhz_area_breakdown.pdf)

## Design Compiler 与功能分析原始产物

| 设计与频率 | DC run | 映射产物与约束 | 原始面积 | 原始时序 | 输入与回执 |
| --- | --- | --- | --- | --- | --- |
| dp_top · 1.20 GHz | [dc_dp_top_12041740](../../../dc_syn/runs/dp_high_frequency/2026-12-05-v1/dc_dp_top_12041740/README.md) | [Verilog](../../../dc_syn/runs/dp_high_frequency/2026-12-05-v1/dc_dp_top_12041740/netlist/dp_top_mapped.v) · [DDC](../../../dc_syn/runs/dp_high_frequency/2026-12-05-v1/dc_dp_top_12041740/netlist/dp_top.ddc) · [SDC](../../../dc_syn/runs/dp_high_frequency/2026-12-05-v1/dc_dp_top_12041740/netlist/dp_top.sdc) | [总面积](../../../dc_syn/runs/dp_high_frequency/2026-12-05-v1/dc_dp_top_12041740/reports/area.rpt) · [层级](../../../dc_syn/runs/dp_high_frequency/2026-12-05-v1/dc_dp_top_12041740/reports/area_hierarchy.rpt) | [Setup](../../../dc_syn/runs/dp_high_frequency/2026-12-05-v1/dc_dp_top_12041740/reports/timing_setup.rpt) · [Hold](../../../dc_syn/runs/dp_high_frequency/2026-12-05-v1/dc_dp_top_12041740/reports/timing_hold.rpt) · [全报告](../../../dc_syn/runs/dp_high_frequency/2026-12-05-v1/dc_dp_top_12041740/reports) | [DC 输入](../../../dc_syn/runs/dp_high_frequency/2026-12-05-v1/dc_dp_top_12041740/inputs/resolved.json) · [冻结 RTL](../../../rtl/DP_verilog_9b5d13ef410fddbf/manifest.json) · [验证](../../../../test/runs/dp_top_eval/v20_n12_1000mhz_nonzero_c_20261204/t8h16q32e64) |

[DDC 层级面积复查](../../../dc_syn/runs/dp_top_area_breakdown/2026-12-04-v1/functional_20261204T102117561144Z/area_hierarchy.rpt) · [逐叶面积](../../../dc_syn/runs/dp_top_area_breakdown/2026-12-04-v1/functional_20261204T102117561144Z/leaf_area.tsv) · [逐单元功能归属](../../../dc_syn/runs/dp_top_area_breakdown/2026-12-04-v1/functional_20261204T102117561144Z/functional_cell_assignment.csv) · [库单元函数](../../../dc_syn/runs/dp_top_area_breakdown/2026-12-04-v1/functional_20261204T102117561144Z/lib_functions.tsv) · [分析来源清单](../../../dc_syn/runs/dp_top_area_breakdown/2026-12-04-v1/functional_20261204T102117561144Z/source.json) · [导出及日志目录](../../../dc_syn/runs/dp_top_area_breakdown/2026-12-04-v1/functional_20261204T102117561144Z)

同一网表的整 DP 功耗和源 DDC 修复链见高频实验。 [高频 PPA 与原始功耗目录](../../dp_high_frequency/2026-12-05-v1/README.md)
