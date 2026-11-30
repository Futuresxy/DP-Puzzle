# Q32E64 单顶层面积恢复复测准备

| 项目 | 记录 |
| --- | --- |
| 顶层 | `dp_top_q32e64`，Q32/E64 MAC/cycle，L8、II=1 |
| 测量工况 | N12 120a TT、0.7 V、85°C、1 GHz、LOCAL28/GLOBAL40、ICG 开启 |
| 已通过 DC 基线 | `dc_dp_top_q32e64_11092358`，面积 11695.214642 µm² |
| 基线峰值面效 | MXFP8 5.472324 TFLOP/s/mm²，MXFP4 10.944647 TFLOP/s/mm²，按 2 OP/MAC |
| 复测配置 | [q32e64-1000mhz-area.json](../constraints/q32e64-1000mhz-area.json) |
| 冻结导出 | `DP_verilog_q32e64_6455ceecc6a380b9` |
| 验证回执 | `20261117T100545556820Z`，七种格式各 961 笔，三组窗口各 5363 笔有效混型输出，RTL 综合门禁通过 |
| 复测状态 | `dc_dp_top_q32e64_11171807` 已通过输入检查并准备，待 DC 许可，面积和时序未测 |

对照 [现稿的 MXDOTP 数据表](../../../paper/data/process_normalization/table_efficiencies.csv) 中 5.523810 TFLOP/s/mm² 的 MXFP8 面效，Q32E64 在 1 GHz 下需达到约 11586.21 µm² 才能追平，比现有基线少 109.01 µm²（0.932%）。该阈值沿用表中的工艺及评估口径。

新配置沿用原时钟、IO、层级、门控和修复约束，开启 `set_max_area 0` 与 `optimize_netlist -area`。本次只准备 Q32E64。冻结导出与旧 DC 基线使用的快照在 CSA 模块文件上有差异，Q32E64 仍采用四组 4:2、与 C 做 3:2，再做一次 CPA。若要单独量化面积恢复的收益，用同一份新导出配原约束另跑对照。

原版 DC X-2025.06 在读取工艺库及 RTL 前报告 `DCSH-1`。FlexNet 诊断包含许可端点连接失败（`-15`），以及可达服务上的功能不存在（`-5`）和用户或主机未获授权（`-39`）。恢复 Design Compiler 的许可后，在当前已准备运行上执行：

```sh
PYTHON=python3.11 bash scripts/dc_syn.sh run --run-id dc_dp_top_q32e64_11171807
PYTHON=python3.11 bash scripts/dc_syn.sh report --run-id dc_dp_top_q32e64_11171807
```

复测需同时通过 setup、hold、电气和 VT 门禁，随后按实测综合面积换算面效。原 DC 基线见[六架构记录](v19_six_dp_20261110.md)。
