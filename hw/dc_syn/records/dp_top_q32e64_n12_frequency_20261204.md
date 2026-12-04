# dp_top 与 Q32E64 高频综合 · N12 TT · 2026-12-04

沿用 1.00 GHz 基线的乘法器复用 RTL，主干核心冻结 ID 为 `DP_verilog_9b5d13ef410fddbf`，Q32E64 薄壳为 `DP_verilog_q32e64_6b4b23590bad5f85`。两者保持 L8 和 II=1。本轮通过展开 DFF 包装、选择性展开组合模块和网表增量优化测试高频。 [1.00 GHz 面积与功耗基线](../../power/records/latest_14_dp_n12_1000mhz_20261204.md)

Design Compiler X-2025.06，TSMC CLN12FFCLL BWP6T 120a、TT、0.7 V、85 °C，ZeroWireload。ICG 开启，LVT 上限 25%，setup/hold uncertainty 为 100/30 ps，I/O max/min delay 为 200/0 ps。所有结论来自综合后、CTS 和布线前的单角时序。 [约束与层级选择](../constraints/README.md) · [工艺配置](../configs/technologies/n12-base-lvt25-tt-0p7v-85c.json)

## 当前 RTL 最高通过点

| 顶层 | GHz | run | 面积（µm²） | Setup（ps） | Hold（ps） | LVT | 全门禁 |
| --- | ---: | --- | ---: | ---: | ---: | ---: | --- |
| `dp_top` | 1.20 | [dc_dp_top_12041740](../runs/dc_dp_top_12041740/README.md) | 14,276.653 | +0.000834 | +1.011431 | 20.31% | 通过 |
| `dp_top_q32e64` | 1.30 | [dc_dp_top_q32e64_12041735](../runs/dc_dp_top_q32e64_12041735/README.md) | 10,645.512 | +0.008225 | +0.000492 | 18.66% | 通过 |

两种顶层先前均通过 1.10 GHz。基础 `dp_top` 使用同一核心快照，原记录在提交 `6f84e5c`，运行 `dc_dp_top_12030022`。同一工况下 Q32E64 的原运行 `dc_dp_top_q32e64_12041226` 仍可重查。 [Q32E64 1.10 GHz 报告](../runs/dc_dp_top_q32e64_12041226/README.md)

## Hold 与 1.41 GHz 路径

- `dp_top` 的 DFF 包装展开版在 1.20 GHz 首轮保留 1 个 hold 违例，最短路径由 `in_b[77]` 到 S1 指数寄存器。独立 hold repair 后，setup 最小裕量保持 +0.003219 ps，hold 达到 +1.011327 ps。面积增加 9.805825 µm²。 [首轮 hold](../runs/dc_dp_top_12041714/reports/timing_hold.rpt) · [修复后 hold](../runs/dc_dp_top_12041735/reports/timing_hold.rpt)
- `dp_top` 选择性展开组合模块后，自动修复仍剩三个 `in_a_datatype[1]` → S1 控制寄存器的 hold 端点。在各 D 引脚串接两级非反相缓冲后，全门禁通过，最终面积 14,276.653140 µm²，比先通过的 DFF 展开版少 5.33%。 [残余路径](../runs/dc_dp_top_12041738/reports/timing_hold.rpt) · [修复后网表](../runs/dc_dp_top_12041740/netlist/)
- Q32E64 的 1.20 GHz 版首轮两处 hold 违例均由 `in_a_datatype[3]` 发出，分别进入 S1 datatype 和 scale exponent 寄存器。独立 hold repair 后，最差裕量从 −4.070595 ps 提升至 +1.035094 ps，setup 最小裕量保持 +0.000596 ps，面积增加 7.004160 µm²。 [首轮 hold](../runs/dc_dp_top_q32e64_12041714/reports/timing_hold.rpt) · [修复后 hold](../runs/dc_dp_top_q32e64_12041726/reports/timing_hold.rpt)
- Q32E64 从仅展开 DFF 到选择性展开规约、缩放、对齐与舍入模块，1.41 GHz setup 最差裕量由 −112.148166 ps 改善至 −54.308414 ps。最差路径由 S5 QE token 指数到 S6 浮点元数据寄存器。该次映射的 S1–S8 均有负 setup 裕量，S5 局部优化和 S1 hold 缓冲各只覆盖其中一部分。 [选择性展开 setup](../runs/dc_dp_top_q32e64_12041717/reports/timing_setup.rpt) · [S6 路径](../runs/dc_dp_top_q32e64_12041717/reports/timing_S6.rpt)
- Q32E64 的 1.30 GHz 版使用同一 RTL。仅展开 DFF 包装时 setup 最差裕量为 −45.693874 ps，选择性展开组合模块后为 +0.008225 ps，hold 为 +0.000492 ps。最差 setup 路径收敛至 S2 公共控制寄存器到 S3 Q 叶子寄存器。 [仅展开 DFF](../runs/dc_dp_top_q32e64_12041721/README.md) · [最终 setup](../runs/dc_dp_top_q32e64_12041735/reports/timing_setup.rpt) · [1.30 GHz 网表](../runs/dc_dp_top_q32e64_12041735/netlist/)
- Q32E64 当前 RTL 在 1.41 GHz 的最佳 setup 裕量为 −45.761704 ps，仍有 541 个 setup 及 1 个 hold 违例端点。隔离 S5 RTL 在同频下的增量综合把 setup 缺口降到 21.385968 ps，剩 391 个 setup 违例端点，hold +1.019582 ps，LVT 24.52%。最差路径仍位于 S5→S6。 [当前 RTL 1.41 GHz 增量报告](../runs/dc_dp_top_q32e64_12041736/README.md)

## 隔离 S5 RTL 对照

改动限于 `dp_group_qe.v` 的 scaled E 路径。两条 lane 的高位在本级进行较窄的符号和，单独产生幅值与缩放后 LZD，便于让无缩放路径并行计算。保留 14×8 缩放乘法、lane 乘法器复用、八级流水与原格式语义。冻结 Q32E64 导出为 `DP_verilog_q32e64_92cf5a5215cdda95`。首轮 1.41 GHz 综合使 setup 最差裕量改善至 −28.378487 ps，剩 421 个 setup 违例端点，hold 最小裕量为 +0.007242 ps，LVT 为 25.18%。最差路径仍为 S5 token 到 S6 浮点元数据寄存器。

七种格式的 7,168 笔真实非零 C 输入和 14,336 笔压力输入分别与原 RTL 位级一致，协议检查通过。该试验源码、快照及综合不在 `hw/` 原始产物目录，主线和 1.00 GHz 功耗所用 RTL 仍为原冻结版本。 [验证输出哈希与综合证据](dp_top_q32e64_n12_frequency_20261204.json)

## 实测运行

| 顶层 | GHz | run | 面积（µm²） | Setup（ps） | Hold（ps） | LVT | 全门禁 |
| --- | ---: | --- | ---: | ---: | ---: | ---: | --- |
| `dp_top` | 1.00 | [dc_dp_top_12041319](../runs/dc_dp_top_12041319/README.md) | 13,843.464 | +0.010967 | +0.009120 | 13.82% | 通过 |
| `dp_top` | 1.10 | `dc_dp_top_12030022` | 14,172.992 | +0.004649 | +1.034275 | 19.32% | 通过 |
| `dp_top` | 1.20 | [dc_dp_top_12041714](../runs/dc_dp_top_12041714/README.md) | 15,070.630 | +0.003219 | -0.000119 | 19.52% | 未通过 |
| `dp_top` | 1.20 | [dc_dp_top_12041722](../runs/dc_dp_top_12041722/README.md) | 14,265.041 | +0.000834 | -31.769499 | 20.23% | 未通过 |
| `dp_top` | 1.20 | [dc_dp_top_12041735](../runs/dc_dp_top_12041735/README.md) | 15,080.436 | +0.003219 | +1.011327 | 19.61% | 通过 |
| `dp_top` | 1.20 | [dc_dp_top_12041738](../runs/dc_dp_top_12041738/README.md) | 14,275.768 | +0.000834 | -31.717330 | 20.31% | 未通过 |
| `dp_top` | 1.20 | [dc_dp_top_12041740](../runs/dc_dp_top_12041740/README.md) | 14,276.653 | +0.000834 | +1.011431 | 20.31% | 通过 |
| `dp_top_q32e64` | 1.00 | [dc_dp_top_q32e64_12041319](../runs/dc_dp_top_q32e64_12041319/README.md) | 9,547.223 | +0.019431 | +0.005826 | 14.89% | 通过 |
| `dp_top_q32e64` | 1.10 | [dc_dp_top_q32e64_12041226](../runs/dc_dp_top_q32e64_12041226/README.md) | 9,904.730 | +0.013530 | +0.002131 | 17.38% | 通过 |
| `dp_top_q32e64` | 1.20 | [dc_dp_top_q32e64_12041714](../runs/dc_dp_top_q32e64_12041714/README.md) | 10,211.807 | +0.000596 | -4.070595 | 18.51% | 未通过 |
| `dp_top_q32e64` | 1.20 | [dc_dp_top_q32e64_12041726](../runs/dc_dp_top_q32e64_12041726/README.md) | 10,218.811 | +0.000596 | +1.035094 | 18.64% | 通过 |
| `dp_top_q32e64` | 1.25 | [dc_dp_top_q32e64_12041734](../runs/dc_dp_top_q32e64_12041734/README.md) | 10,454.999 | +0.012398 | +0.002518 | 19.68% | 通过 |
| `dp_top_q32e64` | 1.30 | [dc_dp_top_q32e64_12041721](../runs/dc_dp_top_q32e64_12041721/README.md) | 10,991.112 | -45.693874 | +0.093266 | 24.36% | 未通过 |
| `dp_top_q32e64` | 1.30 | [dc_dp_top_q32e64_12041735](../runs/dc_dp_top_q32e64_12041735/README.md) | 10,645.512 | +0.008225 | +0.000492 | 18.66% | 通过 |
| `dp_top_q32e64` | 1.41 | [dc_dp_top_q32e64_12041715](../runs/dc_dp_top_q32e64_12041715/README.md) | 10,917.753 | -112.148166 | -3.348798 | 24.49% | 未通过 |
| `dp_top_q32e64` | 1.41 | [dc_dp_top_q32e64_12041717](../runs/dc_dp_top_q32e64_12041717/README.md) | 11,212.739 | -54.308414 | -0.418022 | 24.41% | 未通过 |
| `dp_top_q32e64` | 1.41 | [dc_dp_top_q32e64_12041736](../runs/dc_dp_top_q32e64_12041736/README.md) | 11,428.872 | -45.761704 | -3.216848 | 24.68% | 未通过 |
| `dp_top_q32e64` | 1.41 | `dc_dp_top_q32e64_12041722` | 11,199.468 | -28.378487 | +0.007242 | 25.18% | 未通过 |
| `dp_top_q32e64` | 1.41 | `dc_dp_top_q32e64_12041743` | 11,537.547 | -21.385968 | +1.019582 | 24.52% | 未通过 |

正 setup/hold 值为原报告中最差路径的实际裕量。JSON 另存各级关键路径、违例端点、电气状态、RTL 指纹、DDC 父 run 和产物哈希。高频网表及 SDC 随各 DC 运行归档。本轮 37 个实测功耗点均来自 1.00 GHz 基线。 [JSON](dp_top_q32e64_n12_frequency_20261204.json) · [CSV](dp_top_q32e64_n12_frequency_20261204.csv) · [历史产物清理记录](../maintenance/current_14_artifacts_cleanup_20261204.json)
