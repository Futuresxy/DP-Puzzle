# dp_top 与 Q32E64 的高频功耗 · 2026-12-05

采用 N12 BWP6T 120a、TT、0.7 V、85 °C，ICG 开启，L8、II=1。三个频率与架构组合的综合网表均通过门禁。全部七点重放与 1.00 GHz 基线逐字节相同的原生 K Qwen3-8B 输入，每点 1,024 笔 FP32 C 非零数据。网表先通过合法全模式零输入预热，再完整核对初始化与负载输出。VCS 原生门级 SAIF 采集稳态 512 周期，1.20 和 1.30 GHz 的窗口分别为 426.667008 ns 和 393.845760 ns。Power Compiler 的网、端口与引脚显式注释率为 100%，真实功耗引脚均无 X/Z。功耗口径为综合后零延迟门级活动、CTS 与布线前。 [1.00 GHz 基线](../../dp_ratios_1ghz/2026-12-04-v1/README.md) · [高频综合与网表](dc_runs.md)

| 设计 | 目标 GHz | 精度 | K | 面积（µm²） | 动态（mW） | 静态（mW） | 总功耗（mW） | pJ/MAC | TFLOPS/mm² | TFLOPS/W |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `dp_top` | 1.20 | BF16 | 16 | 14,276.653 | 15.515819 | 0.158557 | 15.674294 | 0.816370 | 2.690 | 2.450 |
| `dp_top` | 1.20 | MXFP8 E4M3 | 32 | 14,276.653 | 16.943960 | 0.160515 | 17.104397 | 0.445427 | 5.379 | 4.490 |
| `dp_top` | 1.20 | MXFP4 E2M1 | 64 | 14,276.653 | 12.648637 | 0.157059 | 12.805708 | 0.166741 | 10.759 | 11.995 |
| `dp_top_q32e64` | 1.20 | MXFP8 E4M3 | 32 | 9,301.561 | 14.396750 | 0.089998 | 14.486748 | 0.377259 | 8.257 | 5.301 |
| `dp_top_q32e64` | 1.20 | MXFP4 E2M1 | 64 | 9,301.561 | 10.662977 | 0.089064 | 10.752026 | 0.140000 | 16.513 | 14.286 |
| `dp_top_q32e64` | 1.30 | MXFP8 E4M3 | 32 | 10,645.512 | 16.421240 | 0.113244 | 16.534475 | 0.397463 | 7.816 | 5.032 |
| `dp_top_q32e64` | 1.30 | MXFP4 E2M1 | 64 | 10,645.512 | 12.384395 | 0.112121 | 12.496521 | 0.150198 | 15.631 | 13.316 |

独立 Q32E64 支持本轮的 MXFP8 E4M3、MXFP4 E2M1 两种格式。峰值吞吐按每个 MAC 两次浮点运算、每拍 K 个 MAC 计算。面效等于峰值吞吐除以总标准单元面积，能效等于峰值吞吐除以实测总功耗。指标使用门级活动窗口的实际频率，分别约为 1199.999040 和 1300.001300 MHz，与目标频率的微差来自 1 fs 模拟时间精度。 [绘图 CSV](data.csv) · [完整 JSON 与来源哈希](data.json)

## 复现

在本机启用 GCC Toolset 10，并为 Verilator 设置 `CXXFLAGS="-std=c++20 -fcoroutines"`。VCS 与 Power Compiler 的工具版本逐点写在 CSV。重跑时使用新的 `--run-id`。

```bash
python3.11 hw/power/scripts/run_power.py --dc-run hw/dc_syn/runs/dp_high_frequency/2026-12-05-v1/dc_dp_top_12041740 \
  --machine hw/power/configs/machine.local.json --lab dp_high_frequency/2026-12-05-v1 \
  --prime-gate --formats bf16,mxfp8_e4m3,mxfp4_e2m1 --run-id power_dp_top_n12_1200mhz_20261205_primed
python3.11 hw/power/scripts/run_power.py --dc-run hw/dc_syn/runs/dp_high_frequency/2026-12-05-v1/dc_dp_top_q32e64_12041735 \
  --machine hw/power/configs/machine.local.json --lab dp_high_frequency/2026-12-05-v1 \
  --prime-gate --formats mxfp8_e4m3,mxfp4_e2m1 --run-id power_q32e64_n12_1300mhz_20261205_primed
```

[dp_top 功耗运行](../../../power/runs/dp_high_frequency/2026-12-05-v1/power_dp_top_n12_1200mhz_20261205_primed/README.md) · [Q32E64 功耗运行](../../../power/runs/dp_high_frequency/2026-12-05-v1/power_q32e64_n12_1300mhz_20261205_primed/README.md)

Q32E64 的 1.20 GHz 两点使用 lane 展开及局部 hold 修复后的网表。 [专项综合与复现](../2026-12-05-v2/README.md) · [功耗运行](../../../power/runs/dp_high_frequency/2026-12-05-v2/power_q32e64_n12_1200mhz_20261205_lane_expanded/README.md)
