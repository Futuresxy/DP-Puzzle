# Prefill GEMM 算力配比 DSE

从重复的 Transformer 层得到算子形状，依次计算有效 FLOPs、预算内各精度算力、K 补齐后的服务时间。每个模型、上下文和精度方案组成一个独立场景。默认对比 [Qwen3-32B](workloads/models/qwen3_32b.json) 和 [Qwen3-30B-A3B](workloads/models/qwen3_30b_a3b.json)，使用 [11 个 K 扩展候选](area_model/hardware/dp11_k_ext.csv) 的全部行。

## 用 Make 生成结果

在仓库根目录执行。计算依赖 NumPy，绘图另需 Matplotlib，版本见 [requirements.txt](dse/requirements.txt)。[Makefile](Makefile) 默认运行一次指定配置，生成数据、Markdown、PNG 和矢量 PDF。

```bash
make -C ratio_dse run
make -C ratio_dse run MODEL=workloads/models/qwen3_32b.json LENGTHS="4097 32K" OUT=results/custom
make -C ratio_dse plot OUT=results/custom
```

[默认配置](configs/operator_dse.json) 使用 4K、32K、128K 及 Q0–Q5。1K 表示 1,024 token。指定长度须在每个模型允许的范围内，程序会在写入前拒绝超限请求。

| Make 变量 | 作用 |
|---|---|
| `CONFIG` | 指定实验 JSON，未设置的参数从该文件继承 |
| `MODEL` 或 `MODELS` | 单个模型 JSON 或多个空格分隔的模型路径 |
| `LENGTHS` | 空格分隔的上下文长度 |
| `RECIPES`、`SCENARIOS` | 精度方案 JSON 及其中要运行的 ID 列表，例如 `SCENARIOS="Q1 Q3"` |
| `HARDWARE`、`ALPHA`、`BETA` | 候选硬件 CSV、基准阵列的面积和功耗占比 |
| `OUT`、`PYTHON` | 输出目录和解释器 |

Make 传入的路径以 `ratio_dse/` 为起点，实验 JSON 内的路径以该 JSON 所在目录为起点。可用 `make -C ratio_dse -n run` 预览命令。将目标换成 `compute` 只算数据，`plot` 只根据 OUT 中的数据重绘，`test` 运行单元测试。直接调用 `python3 ratio_dse/dse/run.py --help` 可查看等价命令行参数。

## 查看结果

[本轮分析与图](results/summaries/2026-12-16-v1/README.md) · [模型与精度模板](workloads/README.md) · [公式及边界](doc/DSE_METHODOLOGY_AND_DESIGN.md)

默认输出到 `ratio_dse/results/operator_dse_v3/`。使用独立的 `--output` 可保留不同批次。

| 文件 | 用途 |
|---|---|
| `summary.md`、`minimax.csv` | 查看每个配比在全部场景中的最大相对吞吐损失，最小者排首位 |
| `operator_scores.csv` | 逐场景、逐配比查看纯计算时间、有效吞吐、相对同场景基线倍数及补齐影响 |
| `operator_costs.csv` | 追溯到每类算子的 M/N/K、有效工作量、模式、激活核数、补齐后 K、时间占比 |
| `precision_mix.csv` | 逐场景的有效 FLOPs，保留原计算格式标签 |
| `hardware_effective.csv` | 核数、DP 数、每 DP 峰值 MAC/cycle、面积和功耗、限核前后的 TFLOP/s |
| `run_meta.json` | 输入指纹、模型上下文边界、展开的精度策略与功耗参考模式 |
| `hardware_effective.{pdf,png}`、`*_speedup_by_context.{pdf,png}` | 全配比预算图、模型折线图。上下文超过六个或单方案有多个长度时，横轴切换为上下文长度 |

状态为 `analytical_uncalibrated`。本阶段只分析 batch=1 的 Prefill GEMM 计算服务时间，未校准模型实际运行吞吐、整芯片功耗或精度质量。硬件输入来自 [1 GHz 单 DP 实验](../hw/lab/dp_ratios_1ghz/2026-12-04-v1/README.md)。
