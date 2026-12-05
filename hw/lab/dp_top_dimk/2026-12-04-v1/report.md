# 基础 `dp_top` 的 BF16 DIMK 面积实验 · N12 TT / 1.00 GHz · 2026-12-04

五点均使用同一保留乘法器复用的 RTL 冻结快照 `DP_verilog_9b5d13ef410fddbf`，以 `(G, 0, 0, 0)` 展开原 `dp_top`。BF16 原生 K 为 `4 × G`，映射单元仍支持原有 11 种格式。保持 `LOCAL_W=27`、`GLOBAL_W=37`、L8、II=1 和 INT8 使能，A/B/C 接口遵循原合同。K=16 引用已采用的 1.00 GHz 基础网表，其余点使用相同约束重新综合。 [参数化说明](../../../../src/spec/dp/dptop/dimk-sweep.md) · [1.00 GHz 基础结果](../../dp_ratios_1ghz/2026-12-04-v1/README.md)

DC X-2025.06，TSMC CLN12FFCLL BWP6T 120a，TT、0.7 V、85 °C。目标周期 1.000 ns，setup/hold uncertainty 100/30 ps，I/O max/min delay 200/0 ps。ICG 开启，LVT 上限 25%，仅展开 DFF 包装层。各点均为综合后、CTS 与布线前标准单元面积。 [约束](../../../dc_syn/constraints/dp-mixed-1000mhz-incremental.json) · [工艺](../../../dc_syn/configs/technologies/n12-base-lvt25-tt-0p7v-85c.json)

| BF16 K | Group 数 | 面积（µm²） | 面积 / K | Δ面积 / ΔK | Setup / Hold（ps） | LVT | 1.00 GHz | DC 运行 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 4 | 1 | 3,826.81 | 956.70 | — | +0.021 / +0.009 | 15.83% | 通过 | [dc_dp_top_12041905](../../../dc_syn/runs/dp_top_dimk/2026-12-04-v1/dc_dp_top_12041905/README.md) |
| 8 | 2 | 7,099.12 | 887.39 | 818.08 | +0.039 / +0.009 | 14.35% | 通过 | [dc_dp_top_12041906](../../../dc_syn/runs/dp_top_dimk/2026-12-04-v1/dc_dp_top_12041906/README.md) |
| 16 | 4 | 13,843.46 | 865.22 | 843.04 | +0.011 / +0.009 | 13.82% | 通过 | [dc_dp_top_12041319](../../../dc_syn/runs/dp_ratios_1ghz/2026-12-04-v1/dc_dp_top_12041319/README.md) |
| 32 | 8 | 27,787.24 | 868.35 | 871.49 | +0.016 / +1.034 | 15.44% | 通过 | [dc_dp_top_12041927](../../../dc_syn/runs/dp_top_dimk/2026-12-04-v1/dc_dp_top_12041927/README.md) |
| 64 | 16 | 54,252.12 | 847.69 | 827.03 | -63.920 / -20.273 | 23.99% | 未通过¹ | [dc_dp_top_12041903](../../../dc_syn/runs/dp_top_dimk/2026-12-04-v1/dc_dp_top_12041903/README.md) |

¹ K=64 产生标准单元映射、层级面积报告和完整网表，leaf 检查通过。原时序报告的 setup/hold 分别有 2,018/47 个违例。对相同 DDC 的只读复核确认 `TIM-134` 来自 `clock`（1,220 个叶级连接端点，DC 按 1,000 个负载估算），未发现漏约束或缺失 I/O delay。原综合门禁将该点标记为 `synthesis_valid=false`，表中保留映射面积和带此条件的 slack。通过的四点也均为综合后 TT 单角结果，setup 裕量很小。 [K=64 DDC 复核](../../../dc_syn/runs/dp_top_dimk/2026-12-04-v1/dc_dp_top_12041903/reports/dimk_timing_audit.rpt)

## 组内和顶层面积

| BF16 K | 基础组（µm²） | S6 全局对齐 | S7 CSA/CPA | S8 FP32 输出 | C 解包 | 顶层其余 |
| --- | --- | --- | --- | --- | --- | --- |
| 4 | 3,021.45 | 200.06 | 52.20 | 216.76 | 9.62 | 326.73 |
| 8 | 6,068.00 | 354.23 | 88.25 | 206.44 | 9.62 | 372.58 |
| 16 | 12,206.89 | 766.07 | 164.86 | 228.67 | 9.62 | 467.36 |
| 32 | 24,781.35 | 1,731.06 | 350.10 | 237.66 | 9.62 | 677.45 |
| 64 | 48,166.69 | 4,048.04 | 626.17 | 219.60 | 9.62 | 1,182.01 |

顶层其余面积包括流水寄存与有效位、格式控制、时钟门控、输出接口及综合插入的缓冲单元。组、S6 全局对齐、S7 压缩与最终 CPA、S8 输出及 C 解包取同一份 DC 层级报告中的实例面积。各模块实例内部的寄存器随实例统计，顶层包边寄存器归入顶层其余项。

## 并行度取舍

- **K=16 是本轮的基础选型。** K=4、8、16 的面积成本由 956.70 降到 887.39、865.22 µm²/(MAC/cycle)。K=4→16 的单位成本下降 9.56%。C 解包始终约 9.62 µm²，前三点的 S8 输出保持在 206～229 µm²，共用输出和控制成本被更多原生 MAC 分摊。
- **K=32 适合需要单周期宽点积的场景。** 修复后 K=32 通过 1.00 GHz，面积是 27,787.24 µm²，单位成本 868.35 µm²/(MAC/cycle)，比 K=16 高约 0.36%。一个 K=32 与两个 K=16 的总面积接近。相较两个 K=16，单个 K=32 在 S8 共用输出上节省 219.67 µm²，但 S6 对齐与 S7 压缩合计增加 219.30 µm²，基本抵消了这部分收益。
- K=32 首轮最差 hold 为 −48.65 ps。先做独立 hold repair，再在六个残留 S1 端点各加三级缓冲并放大一个同功能逻辑门，修复后 hold 裕量为 +1.034 ps。setup、电气和 LVT 同时通过，面积比首轮增加 21.68 µm²。 [首轮运行](../../../dc_syn/runs/dp_top_dimk/2026-12-04-v1/dc_dp_top_12041904/README.md) · [修复结果](../../../dc_syn/runs/dp_top_dimk/2026-12-04-v1/dc_dp_top_12041927/README.md)
- **K=64 的单位映射面积为 847.69 µm²/(MAC/cycle)**，比 K=16 低约 2.0%。全局对齐从 K=32 的 1,731.06 µm² 增至 4,048.04 µm²。setup 最差路径从 S5 的 C 格式寄存器到 S6 浮点元数据寄存器，hold 最差仍是 `in_a_datatype[0]` 到 S1 控制寄存器。该点缺少 1.00 GHz 的可用吞吐证据。

K 是单笔请求的点积宽度。多个较小 DP 可以每拍产出多个彼此独立的 D；若用多个小 DP 并行处理同一条长点积，还要计算跨 DP 的结果规约。上表以单 DP 综合面积计量。 [矢量对比图](../../../../figure/dp_dimk_select/out/dp_top_dimk_n12_1000mhz_20261204.pdf)

## 验证与复现

Verilator 5.030 以各自原生 K 验证 55 个配置/格式组合，合计 56,391 笔。每组合有 1,024 笔同一 Qwen3-8B 采样池的原生 K 切片。25 个可与已发布原生 K 数据比较的组合复现了全部 1,024 笔输入前缀。BF16 共追加 71 笔定向用例，覆盖逐组激活、全组混合符号、相消、符号零、次正规数、无穷和 NaN。五点通过 L8/II=1 协议、定向 BF16 和 MPFR 的 INT32 与特殊值检查。BF16 真实数据的 Hit@1 ULP 分别为 99.90%、99.90%、100.00%、100.00%、99.90%，K=8 的最大误差为 7 ULP。 [逐点来源与 RTL 回执](data.json)

在安装 Verilator、NumPy、支持 C++20 的编译器及 MPFR/GMP 开发库的环境中，使用以下入口重建多 K 测试输入、独立参考结果与逐点回执。

```bash
g++ -O3 -std=c++20 test/testdata_arch/scripts/golden_mpfr.cpp -lmpfr -lgmp -o /tmp/dp_golden_mpfr
python3.11 test/run_dp_dimk.py prepare --mpfr /tmp/dp_golden_mpfr
for k in 4 8 16 32 64; do
  python3.11 test/run_dp_dimk.py verify --k "$k"
done
bash scripts/dc_syn.sh check --profile dimk32 --top-mode dp_top \
  --verify-run test/runs/dp_top_eval/dimk_20261204/k32 \
  --technology hw/dc_syn/configs/technologies/n12-base-lvt25-tt-0p7v-85c.json \
  --constraints hw/dc_syn/constraints/dp-mixed-1000mhz-incremental.json \
  --machine hw/dc_syn/configs/machines/machine.local.json
```

同一组选项传入 `prepare`，然后用生成的 run ID 执行 `run` 和 `report`。用下面的命令按既有运行重建 JSON 和 CSV。K=16 默认引用已采用的 1.00 GHz 基础点。

```bash
python3.11 hw/dc_syn/scripts/report_dp_dimk.py \
  --point 4=dc_dp_top_12041905 --point 8=dc_dp_top_12041906 \
  --point 32=dc_dp_top_12041927 --point 64=dc_dp_top_12041903
```

[报告脚本](../../../dc_syn/scripts/report_dp_dimk.py) · [CSV](data.csv) · [JSON](data.json)
