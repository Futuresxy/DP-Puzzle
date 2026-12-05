# dp_top 点积并行度 DIMK

同一多精度 `dp_top` 使用 1、2、4、8、16 个基础组，BF16 原生 K 分别为 4、8、16、32、64。N12 TT、0.7 V、85 °C，统一目标 1.00 GHz，保留乘法器复用和 ICG。K=16 在通过点中面效最高。K=64 的映射面积可比较，setup 和 hold 均未通过。本扫描测量面积与时序。

CSV 包含各档面积、setup/hold、验收状态和验证回执。`target_area_efficiency_tflops_per_mm2` 按目标频率换算，`passed_area_efficiency_tflops_per_mm2` 仅填入通过点，K=64 为空。 [绘图 CSV](data.csv) · [正式记录](../../dc_syn/records/dp_top_dimk_n12_1000mhz_20261204.md) · [来源 JSON](../../dc_syn/records/dp_top_dimk_n12_1000mhz_20261204.json) · [面效折线图](../../../figure/DP_area_power/dp_top_dimk_area_efficiency_20261204.pdf)

## Design Compiler 原始产物

| BF16 K | DC run | 映射产物与约束 | 原始面积 | 原始时序 | 输入与回执 |
| --- | --- | --- | --- | --- | --- |
| 4 | [dc_dp_top_12041905](../../dc_syn/runs/dc_dp_top_12041905/README.md) | [Verilog](../../dc_syn/runs/dc_dp_top_12041905/netlist/dp_top_mapped.v) · [DDC](../../dc_syn/runs/dc_dp_top_12041905/netlist/dp_top.ddc) · [SDC](../../dc_syn/runs/dc_dp_top_12041905/netlist/dp_top.sdc) | [总面积](../../dc_syn/runs/dc_dp_top_12041905/reports/area.rpt) · [层级](../../dc_syn/runs/dc_dp_top_12041905/reports/area_hierarchy.rpt) | [Setup](../../dc_syn/runs/dc_dp_top_12041905/reports/timing_setup.rpt) · [Hold](../../dc_syn/runs/dc_dp_top_12041905/reports/timing_hold.rpt) · [全报告](../../dc_syn/runs/dc_dp_top_12041905/reports/) | [DC 输入](../../dc_syn/runs/dc_dp_top_12041905/inputs/resolved.json) · [冻结 RTL](../../rtl/DP_verilog_9b5d13ef410fddbf/manifest.json) · [验证](../../../test/runs/dp_top_eval/dimk_20261204/k4/) |
| 8 | [dc_dp_top_12041906](../../dc_syn/runs/dc_dp_top_12041906/README.md) | [Verilog](../../dc_syn/runs/dc_dp_top_12041906/netlist/dp_top_mapped.v) · [DDC](../../dc_syn/runs/dc_dp_top_12041906/netlist/dp_top.ddc) · [SDC](../../dc_syn/runs/dc_dp_top_12041906/netlist/dp_top.sdc) | [总面积](../../dc_syn/runs/dc_dp_top_12041906/reports/area.rpt) · [层级](../../dc_syn/runs/dc_dp_top_12041906/reports/area_hierarchy.rpt) | [Setup](../../dc_syn/runs/dc_dp_top_12041906/reports/timing_setup.rpt) · [Hold](../../dc_syn/runs/dc_dp_top_12041906/reports/timing_hold.rpt) · [全报告](../../dc_syn/runs/dc_dp_top_12041906/reports/) | [DC 输入](../../dc_syn/runs/dc_dp_top_12041906/inputs/resolved.json) · [冻结 RTL](../../rtl/DP_verilog_9b5d13ef410fddbf/manifest.json) · [验证](../../../test/runs/dp_top_eval/dimk_20261204/k8/) |
| 16 | [dc_dp_top_12041319](../../dc_syn/runs/dc_dp_top_12041319/README.md) | [Verilog](../../dc_syn/runs/dc_dp_top_12041319/netlist/dp_top_mapped.v) · [DDC](../../dc_syn/runs/dc_dp_top_12041319/netlist/dp_top.ddc) · [SDC](../../dc_syn/runs/dc_dp_top_12041319/netlist/dp_top.sdc) | [总面积](../../dc_syn/runs/dc_dp_top_12041319/reports/area.rpt) · [层级](../../dc_syn/runs/dc_dp_top_12041319/reports/area_hierarchy.rpt) | [Setup](../../dc_syn/runs/dc_dp_top_12041319/reports/timing_setup.rpt) · [Hold](../../dc_syn/runs/dc_dp_top_12041319/reports/timing_hold.rpt) · [全报告](../../dc_syn/runs/dc_dp_top_12041319/reports/) | [DC 输入](../../dc_syn/runs/dc_dp_top_12041319/inputs/resolved.json) · [冻结 RTL](../../rtl/DP_verilog_9b5d13ef410fddbf/manifest.json) · [验证](../../../test/runs/dp_top_eval/v20_n12_1000mhz_nonzero_c_20261204/t8h16q32e64/) |
| 32 | [dc_dp_top_12041927](../../dc_syn/runs/dc_dp_top_12041927/README.md) | [Verilog](../../dc_syn/runs/dc_dp_top_12041927/netlist/dp_top_mapped.v) · [DDC](../../dc_syn/runs/dc_dp_top_12041927/netlist/dp_top.ddc) · [SDC](../../dc_syn/runs/dc_dp_top_12041927/netlist/dp_top.sdc) | [总面积](../../dc_syn/runs/dc_dp_top_12041927/reports/area.rpt) · [层级](../../dc_syn/runs/dc_dp_top_12041927/reports/area_hierarchy.rpt) | [Setup](../../dc_syn/runs/dc_dp_top_12041927/reports/timing_setup.rpt) · [Hold](../../dc_syn/runs/dc_dp_top_12041927/reports/timing_hold.rpt) · [全报告](../../dc_syn/runs/dc_dp_top_12041927/reports/) | [DC 输入](../../dc_syn/runs/dc_dp_top_12041927/inputs/resolved.json) · [冻结 RTL](../../rtl/DP_verilog_9b5d13ef410fddbf/manifest.json) · [验证](../../../test/runs/dp_top_eval/dimk_20261204/k32/) |
| 64 | [dc_dp_top_12041903](../../dc_syn/runs/dc_dp_top_12041903/README.md) | [Verilog](../../dc_syn/runs/dc_dp_top_12041903/netlist/dp_top_mapped.v) · [DDC](../../dc_syn/runs/dc_dp_top_12041903/netlist/dp_top.ddc) · [SDC](../../dc_syn/runs/dc_dp_top_12041903/netlist/dp_top.sdc) | [总面积](../../dc_syn/runs/dc_dp_top_12041903/reports/area.rpt) · [层级](../../dc_syn/runs/dc_dp_top_12041903/reports/area_hierarchy.rpt) | [Setup](../../dc_syn/runs/dc_dp_top_12041903/reports/timing_setup.rpt) · [Hold](../../dc_syn/runs/dc_dp_top_12041903/reports/timing_hold.rpt) · [全报告](../../dc_syn/runs/dc_dp_top_12041903/reports/) | [DC 输入](../../dc_syn/runs/dc_dp_top_12041903/inputs/resolved.json) · [冻结 RTL](../../rtl/DP_verilog_9b5d13ef410fddbf/manifest.json) · [验证](../../../test/runs/dp_top_eval/dimk_20261204/k64/) |

修复前序运行保留源 DDC、对应约束和报告。

[dc_dp_top_12041923](../../dc_syn/runs/dc_dp_top_12041923/) · [dc_dp_top_12041904](../../dc_syn/runs/dc_dp_top_12041904/)

K=64 的只读复核将高扇出警告定位到时钟网。 [时序复核](../../dc_syn/runs/dc_dp_top_12041903/reports/dimk_timing_audit.rpt)

## RTL 验证与回放输入

K=16 的 DC 使用共同频率实验的基础网表。五档另有原生 K 的独立验证，数据、golden 与输出位于同一批回放目录。 [数据清单](../../../test/runs/dp_top_eval/dimk_20261204/dataset_power_multik_v1/manifest.json) · [回放目录](../../../test/runs/dp_top_eval/dimk_20261204/)

| BF16 K | 验证笔数 | 独立 RTL 证据 |
| --- | --- | --- |
| 4 | 11273 | [独立回执](../../../test/runs/dp_top_eval/dimk_20261204/k4/summary.json) |
| 8 | 11274 | [独立回执](../../../test/runs/dp_top_eval/dimk_20261204/k8/summary.json) |
| 16 | 11276 | [独立回执](../../../test/runs/dp_top_eval/dimk_20261204/k16/summary.json) |
| 32 | 11280 | [独立回执](../../../test/runs/dp_top_eval/dimk_20261204/k32/summary.json) |
| 64 | 11288 | [独立回执](../../../test/runs/dp_top_eval/dimk_20261204/k64/summary.json) |
