# 工作负载职责

从模型 JSON 和 trace 计算 Prefill FLOPs 的实操见[多精度工作负载分析](workload-analysis.md)，含 Qwen3、DeepSeek-V4.1 示例和[类别 × 精度交叉表](workload-analysis-breakdown.csv)。

后续保存 GEMM 形状、batch、依赖、频次、数据布局、精度资格、输入来源及初始/最终存储状态。真实 trace 与量化/质量验证通过 ID/hash 关联。

单 GEMM、多 GEMM 集合、训练/推理阶段与端到端模型是不同评价范围，不能混称。大型张量和原始 trace 外部归档；配置、精简统计和引用元数据进入 Git。

## 从代码读一遍 DSE

在 `ratio_dse/` 目录执行：

```bash
python3 -B dse/run.py --config configs/canonical_qwen3_32b.json \
  --no-plots --output results/qwen3_reading
```

输出目录里的四张表依次给出评估用到的算力、请求分布、计算量和加速比。单位为 TFLOP/s 的硬件算力与单位为 FLOP/请求的负载分表保存。

| 文件 | 怎么读 |
| --- | --- |
| `hardware.csv` | 每行是一个「候选配比 × 精度」，包含物理核数 `physical`、开启核数 `active` 和有效算力 `tflops` |
| `context_weights.csv` | 每行是一个 `(lower_tokens_exclusive, upper_tokens]` 桶，包含请求数和请求占比 |
| `weighted_work.csv` | 每行是一个「长度口径 × 精度情景」，H/Q/E 列是 BF16、FP8、FP4 的 Trace 加权平均 FLOP/请求 |
| `fixed_scores.csv` | 每行是一个「候选配比 × 精度情景」，包含平均计算时间、基线时间和加速比 |
| `summary.md` | 硬件与加速比摘要，以及均衡型和一技之长型推荐 |

1. 先读 [run.py 的 `main()`](../dse/run.py)。它按顺序读入实验配置、创建硬件模型、计算负载、合并评估、扫描预算和写出结果。
2. 读 [chip.py](../area_model/chip.py) 的 `Chip.__init__()`、`counts()`、`active()` 和 `hardware()`，沿着单 DP PPA 追踪到各精度芯片算力。
3. 读 [workload.py](../compute_model/workload.py) 的 `read_trace_histogram()`。Trace CSV 的 `input_tokens,requests` 先变成每个区间的请求数和占比。
4. 继续读 `work_inputs()`，再顺着它调用的 [generic_model.py](../compute_model/generic_model.py) 看模型怎么展开 GEMM。回到 `work_inputs()` 时，看每种长度的计算量怎样乘次数、归入 H/Q/E，再除以总请求数。
5. 回到 `run.py` 的 `fixed_case()`，看「计算量 ÷ 算力」怎样形成计算时间，再去 [evaluate.py](../dse/evaluate.py) 看加速比如何用于两类选型。
6. 最后读 [budgets.py](../dse/budgets.py)。它在面积与功耗参数变化时重复第 5 步中的时间估算，汇总参数区间内的收益。需要追溯硬件 CSV 的实验来源时，可读 [build_dp11_inputs.py](../area_model/build_dp11_inputs.py)。

默认 `upper_edge` 以桶上界代表桶内请求，`observed` 使用 CSV 里的原始长度。两种口径都能查看同一份 Trace 的桶占比。加 `--verbose` 可以同时写出逐算子的 FLOP、迁移后的精度、每个桶的时间和预算扫描明细。
