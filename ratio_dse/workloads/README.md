# 工作负载职责

从模型 JSON 和 trace 计算 Prefill FLOPs 的实操见[多精度工作负载分析](workload-analysis.md)，含 Qwen3、DeepSeek-V4.1 示例和[类别 × 精度交叉表](workload-analysis-breakdown.csv)。

后续保存 GEMM 形状、batch、依赖、频次、数据布局、精度资格、输入来源及初始/最终存储状态。真实 trace 与量化/质量验证通过 ID/hash 关联。

单 GEMM、多 GEMM 集合、训练/推理阶段与端到端模型是不同评价范围，不能混称。大型张量和原始 trace 外部归档；配置、精简统计和引用元数据进入 Git。

## 从模型结构定位 Prefill GEMM

[英文简图 · draw.io](prefill-kernels.drawio) · [两页矢量 PDF](prefill-kernels.pdf)。第 1 页聚焦 DeepSeek-V4.1-Flash 的 10 项核心计算，左侧展开投影、滑窗、全局稀疏注意力和索引，右侧展开路由与共享专家。第 2 页为 Qwen3-32B。将鼠标悬停在 draw.io 中的算子节点上，可查看对应的 JSON 算子名和 P0 精度。

DeepSeek 简图省略末位 LM Head，计算和占比分母仍保留全部 11 项。按下文的 `upper_edge` 口径，末位词表投影每请求固定为 2 × 5120 × 129280 = 1,323,827,200 FLOP，约占 2,498.6984 TFLOP/请求的 0.000053%。四类占比按 FLOP 汇总，索引器单列，未将其与主注意力合并。

[答辩用模型结构图 · draw.io](model-architecture.drawio) · [五页矢量 PDF](model-architecture.pdf) · [答辩讲稿、输入模板与常见问题](prefill-defense.md)。按箭头从下往上读。第 1 页把 DeepSeek 的 11 项公式放回模型结构，第 2 页展开 Qwen 的 GQA 和稠密 MLP。第 3 页展示完整 CED 和重复层组，第 4 页对照 SWA、Full、Reuse 与 Reindex。第 5 页用路由专家示范如何将 JSON 字段换算为 FLOP。局部和全局 KV 在主注意力中合并，模板按两类有效配对分别计入 QKᵀ 和 PV。色块只示意可见位置。索引器另计 QKᵀ，Top-K 选择没有独立 FLOP 项。

[可编辑的三页 draw.io 图](prefill-gemm.drawio) · [矢量 PDF](prefill-gemm.pdf)。前两页按数据流读，第三页按计算量读。彩色节点标出 DSE 计入的乘法，灰色节点补充模型结构。图中精度取 P0 执行档位，算子名对应 [展开器](../compute_model/generic_model.py) 输出的 `kernel`。模板行数和实际 GPU kernel 启动次数没有一一对应关系。

1. **DeepSeek-V4.1-Flash** 的 [11 项模板](models/deepseek_v41_simplified.json)覆盖 2 项专家 FFN、5 项注意力投影、2 项主注意力、1 项索引打分和末位 LM head。20 层编码器都做 SWA，18 层还做全局稀疏注意力，其中 3 个 Full 层计算索引 QKᵀ。Reuse 层沿用全局 KV 和索引，仍计算主 QKᵀ 和 PV。`attn_kv_reuse.layers=5` 是 KV 投影成本的近似。解码器 KV 构建与回放、Engram、mHC、路由打分及 Top-K 选择没有独立条目。详见[逐项推导](../doc/deepseek-v41-prefill-gemm-walkthrough.md)、[官方报告图 3、图 4](https://arxiv.org/html/2609.19969v1#S2)与[推理配置](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash/blob/dba1be0a40aa45a94ad051997016db3960a90277/inference/config.json)。
2. **Qwen3-32B** 的 [模型维度](models/qwen3_32b.json)展开为每层 9 项，共 64 层，最后加 1 项 LM head。Dense FFN 使用迁移角色 `ffn_routed`，模型本身没有 MoE 路由。[官方配置](https://huggingface.co/Qwen/Qwen3-32B/blob/main/config.json)的 `max_position_embeddings` 为 40,960。DSE 的 1,048,576 是扫描上限，长序列外推只用于分析算术需求。
3. **计算量对照**使用 [DeepSeek](../configs/canonical_deepseek_v41.json) 和 [Qwen](../configs/canonical_qwen3_32b.json) 的 `upper_edge` 设置与 [2,047 条请求的长度直方图](traces/agent_first_histogram.csv)。按模型分别归一化。先将各桶的算子 FLOP 乘以请求数，再求和并除以全部已计入算子的总 FLOP。下列命令在 `ratio_dse/` 下复算每项的占比。8K 和 1M 两列只用于 DeepSeek 长度对照。

```bash
python3 -B - <<'PY'
import json
from collections import Counter
from pathlib import Path
from compute_model.workload import load_model, read_trace_histogram

for name in ("deepseek_v41", "qwen3_32b"):
    base = Path("configs")
    cfg = json.loads((base / f"canonical_{name}.json").read_text())
    model, expand = load_model(base / cfg["model"])
    _, bins = read_trace_histogram(base / cfg["trace"], cfg["contexts"])
    cases = {"Trace": [(b["upper_tokens"], b["requests"]) for b in bins]}
    if name == "deepseek_v41":
        cases.update({"8K": [(8192, 1)], "1M": [(1048576, 1)]})
    for case, lengths in cases.items():
        counts = Counter()
        for length, requests in lengths:
            for op in expand(length, model):
                counts[op["kernel"]] += requests * op["flops"]
        total = sum(counts.values())
        for kernel, flops in counts.most_common():
            print(name, case, kernel, f"{flops / total:.4%}")
PY
```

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
