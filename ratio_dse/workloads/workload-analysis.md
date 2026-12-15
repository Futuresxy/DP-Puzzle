# 从模型 JSON 和 trace 得到多精度 Prefill 计算量

> 本文记录旧版请求加权结果。当前按每个上下文单独评估，见 [现行模板](README.md)。

**模型 JSON 决定每个算子做多少乘加和它的原始精度，迁移 JSON 决定各情景下用什么精度记账，trace CSV 决定各输入长度出现多少次。** 把三者交给 `work_inputs()`，就能得到各精度的平均 FLOPs/request。保留中间记录里的 `role`，还能把同一份结果拆到 FFN、注意力投影、注意力核心等类别。

本文用仓库里的 **Qwen3-32B** 和 **DeepSeek-V4.1-Flash 简化模板**贯穿说明，另用 Qwen3-235B-A22B 说明通用 Transformer 路径怎样处理 MoE。下面的数字均为单请求、`batch=1` 的 Prefill 核心矩阵计算量。1 次乘加计 2 FLOPs，`1 TFLOP = 10¹² FLOPs`。

```mermaid
flowchart LR
    A[模型 JSON] --> C[给定 L 展开算子及 FLOPs]
    B[Trace 中的输入长度和请求数] --> C
    B --> F[按请求数加权]
    D[迁移 JSON] --> E[按情景确定计算精度]
    C --> E
    E --> F
    F --> G[按情景、类别和精度统计]
```

## 1. 四份输入各管什么

| 输入 | 用途 | 现有例子 |
| --- | --- | --- |
| 模型 JSON | `arch` 选择计算器。填写模型维度或逐项算子公式，以及原始精度 | [Qwen3-32B](models/qwen3_32b.json)、[Qwen3-235B-A22B](models/qwen3_235b_a22b.json)、[DeepSeek](models/deepseek_v41_simplified.json) |
| 迁移 JSON | 填 `scenario` 的继承和精度变更规则。仓库统一规则按 `role` 匹配 | [P0–P5](migrations/migrations_canonical.json) |
| Trace CSV | `input_tokens,requests` 表示长度为 `input_tokens` 的请求有多少条 | [Agent 首次 Prefill 长度直方图](traces/agent_first_histogram.csv) |
| 实验 JSON | 把以上三种输入连起来，用 `contexts` 定义桶上界，用 `scenarios` 选择要统计的情景。完整 DSE 还从这里读取硬件和预算 | [Qwen3 实验](../configs/canonical_qwen3_32b.json)、[DeepSeek 实验](../configs/canonical_deepseek_v41.json) |

实验 JSON 内的文件路径相对于实验 JSON 所在目录。`load_model()` 根据 `arch` 返回配置和相应的 Prefill 计算函数。`dse/run.py` 负责解析路径、选择长度口径和写 CSV。单算工作量时可直接调用 `work_inputs()`，只传 `model`、`migrations`、`trace` 三个文件路径。 [模型分发](../compute_model/workload.py#L23-L30) · [运行入口](../dse/run.py#L102-L132)

## 2. 从模型 JSON 算出一个请求的计算量

### Qwen3-32B 用模型维度自动展开

`arch: transformer` 使用通用展开器。Qwen3-32B 的模板给出 64 层、隐藏宽度 5,120、64 个 query head、8 个 KV head、head dimension 128、FFN 中间宽度 25,600。每层展开 Q/K/V/O 投影、`QKᵀ` 与 `PV` 两个注意力乘法、FFN 的 gate/up/down，最后给整个模型加一条 LM head。`default_precisions` 按算子名覆盖默认 BF16，例如可以分别填 `q_proj` 和 `attn.qk`。 [配置](models/qwen3_32b.json) · [逐层展开](../compute_model/generic_model.py#L135-L184)

- **投影。** 序列长度为 `L`。一层 Q 投影的 `[M,N,K] = [L,64×128,5120]`，K/V 投影的 `[M,N,K] = [L,8×128,5120]`，O 投影的 `[M,N,K] = [L,5120,64×128]`。当 `L=8192` 时，第一层 Q 投影是 `2×8192×8192×5120 = 687,194,767,360 FLOPs`。四种投影分别乘层数后归入 `attn_proj`。
- **注意力核心。** 因果掩码下第 `t` 个 token 访问 `t` 个位置，配对数为 `A(L)=L(L+1)/2`。一层 `QKᵀ` 和 `PV` 各计 `2×64×128×A(L)`。`L=8192` 时 `A=33,558,528`，两个乘法、64 层合计 `70,377,334,112,256 FLOPs`，归入 `attn_core`。
- **FFN 与 LM head。** 每层 gate/up/down 各计 `2×L×5120×25600`。64 层合计 `412,316,860,416,000 FLOPs`，仓库把 Dense FFN 也归到 `ffn_routed`，因此它与 MoE routed FFN 共用迁移规则。LM head 采用 `M=1`，每请求只计算一个位置的 logits，归入 `head_ctrl`。

换成 **Qwen3-235B-A22B** 时仍走这条路径。模板有 94 个 MoE 层、128 个候选专家，每 token 激活 8 个，专家中间宽度为 1,536。代码用 `num_active_experts=8` 重复 gate/up/down 的 FLOPs。`L=8192` 时，routed FFN 是 `2×8192×4096×1536×3×8×94 = 232,546,709,274,624 FLOPs`，全模型被计入的 GEMM 合计约 `445.728 TFLOP`。这一步只用每 token 激活数记账，具体 token 路由、专家负载不均和通信需要另行建模。 [MoE 配置](models/qwen3_235b_a22b.json) · [MoE 分支](../compute_model/generic_model.py#L164-L180)

### DeepSeek-V4.1 直接声明核心算子

`arch: gemm_template` 适合层内结构各异、需要单独指定计算公式的模型。仓库的 DeepSeek 文件显式列了 11 项核心 GEMM。每项用 `name`、`role`、`precision` 标记算子，`formula` 决定怎样代入 `L`，`layers` 和 `repeat` 指定乘数。`layers` 计该项出现的层数，`repeat` 计每层重复次数，两者默认都是 1。注意力公式的 `qk_pv_mult` 默认是 2，分别计 QK、PV。 [DeepSeek 模板](models/deepseek_v41_simplified.json#L5-L16) · [公式实现](../compute_model/generic_model.py#L187-L248)

| `formula` | 单项 FLOPs，以下公式均再乘 `repeat × layers` | DeepSeek 示例 |
| --- | --- | --- |
| `dense` | `2 × (L × token_mult) × n × k`，`token_mult` 默认 1 | 路由/共享专家 FFN、各类注意力投影 |
| `fixed_dense` | `2 × m × n × k`，`m` 默认 1 | LM head |
| `causal_attn` | `2 × heads × head_dim × floor(A(L)/kv_compress) × qk_pv_mult`，`kv_compress` 默认 1 | 全局 QK 索引器，压缩因子 2，只计 QK |
| `swa_attn` | `2 × heads × head_dim × S(L,window) × qk_pv_mult` | 滑动窗口核心 `window=128` |
| `sparse_attn` | `2 × heads × head_dim × S(L,topk) × qk_pv_mult` | 稀疏核心 `topk=512` |

这里 `A(L)=L(L+1)/2`，而 `S(L,c)=∑ₜ min(t,c)`，其中 `t` 从 1 到 `L`。上下文超过上限 `c` 后，每多一个 token 增加 `c` 对。因此 DeepSeek 的窗口和稀疏注意力主项在足够长时按 `L` 增长，`index_full_qk` 仍保留二次项。

取 `L=8192`，可以检查三个不同类别的算子。

- `moe_routed_ffn` 的 `M=8192×6=49152`，`N=2304`，`K=5120`。三次投影和 20 层合计 `2×49152×2304×5120×3×20 = 69,578,470,195,200 FLOPs`，记入 `ffn_routed × FP8`。
- `attn_global_qkpv` 有 `S(8192,512)=4,063,488` 对，`2×64×512×4,063,488×2×18 = 9,586,970,984,448 FLOPs`，记入 `attn_core × BF16`。另有滑窗项 `2,727,472,005,120 FLOPs`，加起来是该类别的 `12,314,442,989,568 FLOPs`。
- `index_full_qk` 有 `floor(33,558,528/2)=16,779,264` 对，`2×32×128×16,779,264×1×3 = 412,367,192,064 FLOPs`，记入 `head_ctrl × FP4`。同属 `head_ctrl` 的 `lm_head` 则是 `1,323,827,200 FLOPs` 的 BF16。同一个 `role` 可以包含多种精度。

对注意力项直接读输出中的 `flops`。表里的 `m/n/k/repeat` 用来描述算子形状和重复次数，因果掩码、窗口和压缩后的实际配对数由公式计算。模板输出的 `layer_id` 是 JSON 条目索引，一行已含 `layers` 的乘数。 [输出行构造](../compute_model/generic_model.py#L234-L247)

## 3. 同一份计算量怎样分配给不同精度

`P0` 采用模型 JSON 的原始精度。每个后继情景先继承父情景，再把目标类别的算子迁移到指定精度。默认规则为 `monotonic: true`，原始精度已经低于目标时保留原始值。FP32 若出现，单独记入 `excluded_fp32_flops`，下游的三精度需求数组只取 BF16、FP8、FP4。 [迁移配置](migrations/migrations_canonical.json) · [迁移实现](../compute_model/workload.py#L33-L70) · [精度解析](../compute_model/workload.py#L112-L126)

| 情景 | 在父情景基础上的变更 |
| --- | --- |
| P0 | 读取模板原始精度 |
| P1 | `ffn_routed`、`ffn_shared`、`attn_proj` → FP8 |
| P2 | `attn_core` → FP8 |
| P3 | `ffn_routed`、`ffn_shared` → FP4 |
| P4 | `attn_proj` → FP4 |
| P5 | `attn_core` → FP4 |

下表在同一 `L=8192` 下并排看 `role × precision`。单位是 TFLOP，精度写在数值前。DeepSeek 的 `head_ctrl` 在所有情景里保留索引器 FP4 和 LM head BF16，因为规则没有给这个类别设置目标。

| `role` | Qwen3-32B P0 | Qwen3-32B P4 | DeepSeek P0 | DeepSeek P4 |
| --- | ---: | ---: | ---: | ---: |
| `ffn_routed` | BF16 412.316860 | FP4 412.316860 | FP8 69.578470 | FP4 69.578470 |
| `ffn_shared` | 0 | 0 | FP8 11.596412 | FP4 11.596412 |
| `attn_proj` | BF16 98.956046 | FP4 98.956046 | BF16 10.995116 + FP8 29.850023 | FP4 40.845139 |
| `attn_core` | BF16 70.377334 | FP8 70.377334 | BF16 12.314443 | FP8 12.314443 |
| `head_ctrl` | BF16 0.001556 | BF16 0.001556 | BF16 0.001324 + FP4 0.412367 | BF16 0.001324 + FP4 0.412367 |
| **合计** | **581.651797** | **581.651797** | **134.748155** | **134.748155** |

迁移只改变精度标签，FLOPs 来自原有矩阵形状和配对数。这里的 `BF16`、`FP8`、`FP4` 是算术工作量的三档标签，在 `cases.csv` 和 `weighted_work.csv` 分别写成 `H`、`Q`、`E`。下游硬件模型将三列映射到 BF16、MXFP8、MXFP4 吞吐，并按各档 FLOPs 除以对应的 FLOP/s 得到解析服务时间。 [工作量输出](../compute_model/workload.py#L176-L202) · [硬件映射与服务时间](../area_model/chip.py#L175-L184)

## 4. Trace 怎样把单请求计算量变成平均负载

仓库的 trace 有 **1,971 个不同长度、2,047 个请求**，长度从 1,490 到 983,470。用 Qwen3-32B 算第一条 `1490,1`，两种方法分别代入不同的长度。

- `observed` 用长度 `1490` 运行模型一次，按这一行的请求数 `1` 加权。Qwen3-32B 在这个长度下算出 `95,323,814,625,280 FLOPs`。
- `upper_edge` 把 `1490` 向上归入 `2048` 桶，用模型在 `2048` 的计算量 `132,219,976,548,352 FLOPs` 代表这一条请求。整个 `(1024,2048]` 桶有 5 条请求，所以该桶对平均值的贡献是 `5/2047 × 132,219,976,548,352 FLOPs`。

对任意情景、类别和精度，记 `F(L)` 为该组在长度 `L` 下的 FLOPs，`c(L)` 为 trace 中该长度的请求数，`b(L)` 为该长度所属桶的上界。用这三个量写出两种平均值。

```text
observed    = ΣL [c(L) × F(L)]    / ΣL c(L)
upper_edge  = ΣL [c(L) × F(b(L))] / ΣL c(L)
```

`contexts` 必须严格递增，末端覆盖所有 trace 长度，且在模板的 `max_context` 内。长度恰好等于桶上界时归入该桶。`observed` 仍会生成 `contexts` 上各点的解释表，平均值用的仍是原始长度。因为注意力等项对 `L` 的依赖非线性，先算平均输入长度再代入模型通常会得到另一组结果。 [分桶和计算长度](../compute_model/workload.py#L129-L159) · [请求加权](../compute_model/workload.py#L180-L196)

### 同一份 trace 的实际输出

下表是 `weighted_work.csv` 的均值，单位为 **TFLOP/request**。计算量保留 6 位小数。

| 模板 | 长度口径 | 情景 | BF16 | FP8 | FP4 | 合计 |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| Qwen3-32B | `observed` | P0 | 32090.810973 | 0 | 0 | 32090.810973 |
| Qwen3-32B | `observed` | P4 | 0.001556 | 26390.219729 | 5700.589688 | 32090.810973 |
| Qwen3-32B | `upper_edge` | P0 | 64440.728479 | 0 | 0 | 64440.728479 |
| Qwen3-32B | `upper_edge` | P4 | 0.001556 | 56203.101343 | 8237.625579 | 64440.728479 |
| DeepSeek | `observed` | P0 | 263.247035 | 1237.905271 | 154.630194 | 1655.782500 |
| DeepSeek | `observed` | P4 | 0.001324 | 140.652385 | 1515.128791 | 1655.782500 |
| DeepSeek | `upper_edge` | P0 | 380.550845 | 1788.832504 | 329.315047 | 2498.698396 |
| DeepSeek | `upper_edge` | P4 | 0.001324 | 203.396283 | 2295.300789 | 2498.698396 |

同一模型同一长度口径下，P0 和 P4 的总量一致。切换到 `upper_edge` 后，Qwen3-32B 的均值是 `observed` 的约 **2.01 倍**，DeepSeek 简化模板约 **1.51 倍**。在这份 trace 上，桶上界的替换对 Qwen3 的全因果注意力影响更大。Qwen3-235B 的 `observed` 和 `upper_edge` 总量分别为 `42577.886179` 和 `88064.415299 TFLOP/request`。

## 5. 在仓库里复跑并找到数据

从 `DP-Puzzel/ratio_dse` 执行完整入口。`--verbose` 保留明细，下面让固定预算评估用桶上界、扫描用原始长度，因此一次执行会同时写两套 `weighted_work.csv` 行。单看 Qwen3-235B 时，使用 `configs/canonical_qwen3_235b.json`。

```bash
for model in qwen3_32b deepseek_v41; do
  python3 -B dse/run.py \
    --config "configs/canonical_${model}.json" \
    --fixed-lengths upper_edge --sweep-lengths observed \
    --no-plots --verbose --output "/tmp/dp-workload-${model}"
done
```

| 想看什么 | CSV | 怎么读 |
| --- | --- | --- |
| 每个桶的请求次数 | `context_weights.csv` | `upper_tokens`、`requests`、`weight` |
| 一个上下文长度的算子及原始精度 | `layer_operators.csv` | 筛 `context`，按 `role,precision` 求和 `flops` |
| 跨层汇总后的算子计算量 | `operator_flops.csv` | `context,kernel,native_precision,flops`。需要类别时从迁移表取 `migration_group` |
| 情景如何分配计算精度 | `scenario_operators.csv` | 以 `scenario,kernel,native_precision` 找 `compute_precision`。统一按角色迁移的配置中，`migration_group` 对应 `role` |
| 单个桶上界的各精度总计算量 | `cases.csv` | 筛 `scenario,context`，看 `H_flops,Q_flops,E_flops` |
| 整份 trace 的平均精度负载 | `weighted_work.csv` | 筛 `length_method,scenario`，看 `H_mean_flops,Q_mean_flops,E_mean_flops` |

内置 `weighted_work.csv` 已经把类别加总。要得到**整个 trace 的类别 × 精度交叉表**，桶上界口径可把 `layer_operators.csv` 和 `scenario_operators.csv` 按 `kernel` 与原始精度对应，再乘桶的 `requests`。原始长度口径需要对每个真实长度取算子行，因为完整 CLI 的算子明细只落盘到 `contexts` 所列的长度。 [明细生成](../compute_model/workload.py#L162-L183) · [CSV 写出开关](../dse/run.py#L143-L154)

### 只计算 workload 并导出交叉表

下面的命令也在 `DP-Puzzel/ratio_dse` 执行，需要 Python 3.10+ 与 NumPy。它直接调用项目的 `work_inputs()` 获取迁移映射和桶上界明细，用同一个模型计算函数补齐 `observed` 的原始长度明细。`total_flops` 是整份 trace 的整数计数，`mean_flops` 是除以 `requests` 的结果。文档配套的 [交叉表 CSV](workload-analysis-breakdown.csv) 由这条命令生成，覆盖三个模板、两种长度口径和全部 P0–P5 情景。零计算量的组合省略。

```bash
python3 -B - > /tmp/workload-analysis-breakdown.csv <<'PY'
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
import csv
import json
import sys

from compute_model.workload import load_model, work_inputs

writer = csv.writer(sys.stdout, lineterminator='\n')
writer.writerow(['model', 'length_method', 'scenario', 'role', 'precision',
                 'requests', 'total_flops', 'mean_flops'])

for name in ('qwen3_32b', 'qwen3_235b', 'deepseek_v41'):
    config_path = Path(f'configs/canonical_{name}.json')
    cfg = json.loads(config_path.read_text())
    paths = {key: config_path.parent / cfg[key] for key in ('model', 'migrations', 'trace')}
    _, tables = work_inputs(cfg, paths, ['upper_edge', 'observed'])
    model, prefill = load_model(paths['model'])
    with paths['trace'].open(newline='') as stream:
        histogram = {int(row['input_tokens']): int(row['requests'])
                     for row in csv.DictReader(stream)}
    requests = sum(histogram.values())
    bins = {row['upper_tokens']: row['requests'] for row in tables['context_weights']}
    by_context = defaultdict(list)
    for row in tables['layer_operators']:
        by_context[row['context']].append(row)
    compute_precision = {
        (row['scenario'], row['kernel'], row['native_precision']): row['compute_precision']
        for row in tables['scenario_operators']
    }

    for method, lengths in (('upper_edge', bins), ('observed', histogram)):
        native_work = Counter()
        for length, count in lengths.items():
            if count == 0:
                continue
            rows = by_context[length] if method == 'upper_edge' else prefill(length, config=model)
            for row in rows:
                native_work[row['role'], row['kernel'], row['precision']] += row['flops'] * count

        for scenario in cfg['scenarios']:
            totals = Counter()
            for (role, kernel, native), flops in native_work.items():
                precision = compute_precision[scenario, kernel, native]
                totals[role, precision] += flops
            for (role, precision), flops in sorted(totals.items()):
                if flops:
                    mean_flops = Decimal(flops) / requests
                    writer.writerow([model.name, method, scenario, role, precision,
                                     requests, flops, format(mean_flops, '.6f')])
PY
```

换自己的数据时，先挑一种 `arch`，检查单个 `L` 下的几个算子能否用公式复算，再在实验 JSON 里换到自己的模型、trace 和迁移规则。比如把一个算子原始精度设成 `FP8`，先看 P0 是否把对应计算量记到 FP8，再选一个会迁移该 `role` 的情景，看相同 FLOPs 如何转移到 FP4。保持 `kernel` 名称在全模型内对应同一个类别，因为现有迁移实现用算子名回查 `role`。 [迁移匹配键](../compute_model/workload.py#L162-L179)

## 6. Chunked prefill 会改变这份计算量吗

**同一个冷启动请求从头处理，前块的 KV 保留给后块，且算子精度和可见位置规则一致时，切块后所有块的逻辑 FLOPs 之和与整段 Prefill 一致。** `chunked prefill` 是调度方式。vLLM 等推理引擎会把长 prompt 分到多个调度步，并可以把其中一块与别的请求的 decode 一同执行。`upper_edge` 则是统计时把整个请求的长度替换成桶上界。 [vLLM 的 Chunked Prefill 文档](https://docs.vllm.ai/en/stable/configuration/optimization/#chunked-prefill)

以 Qwen3 的全因果注意力为例。当前块有 `C` 个新 token，前面已有 `P` 个 token，这一块中的第 `i` 个 query 能看到 `P+i` 个位置。新增的 query–key 对数是 `C×P + C(C+1)/2 = A(P+C)−A(P)`。前一项是当前块查询历史 KV，后一项是块内下三角。把每块的差分相加，中间项抵消，得到整个请求的 `A(L)`。 [Sarathi-Serve §4.3](https://www.usenix.org/system/files/osdi24-agrawal.pdf#page=6)

将 `L=8192` 分成 4 个 `C=2048` 的块，每个 query head 的配对数如下。每个配对会按第 2 节的公式计入 QK 和 PV。

| 块 | 已处理 `P` | 跨块 `C×P` | 块内 `C(C+1)/2` | 该块总配对数 |
| --- | ---: | ---: | ---: | ---: |
| 1 | 0 | 0 | 2,098,176 | 2,098,176 |
| 2 | 2,048 | 4,194,304 | 2,098,176 | 6,292,480 |
| 3 | 4,096 | 8,388,608 | 2,098,176 | 10,486,784 |
| 4 | 6,144 | 12,582,912 | 2,098,176 | 14,681,088 |
| **合计** | | **25,165,824** | **8,392,704** | **33,558,528** |

若把每块当成独立的 2,048-token 请求来调用模型，就只数到了表里的块内配对，Qwen3 的注意力计算量会少算约 75%，还会把 LM head 多计三次。基于 token 数线性增长的投影和 FFN，本来就可以按 `C` 分块求和。当前模型的 LM head 只在最后需要 logits 时计一次。

DeepSeek 简化模板也可以沿用全局位置。滑窗和稀疏注意力用 `S(P+C,c)−S(P,c)`，包含跨块仍然可见的 KV。压缩索引器按模板定义取 `floor(A(P+C)/2)−floor(A(P)/2)`，因此保留整段计算的取整方式。这个等价性针对现有计数公式，服务端实际采用的索引、压缩状态和块边界仍需用运行证据核对。 [DeepSeek 模板](models/deepseek_v41_simplified.json#L13-L16) · [模板算术公式](../compute_model/generic_model.py#L217-L230)

| 要回答的问题 | 现有统计能覆盖什么 |
| --- | --- |
| 整个冷启动请求要做多少各精度的有效乘加 | 可直接用整段 `L` 核算。块大小本身无需写入这份 trace |
| 之前的请求已缓存前 `P` 个 token，当前请求还要算多少 | 需要实际命中的 token 数。理想的全因果情形中，线性项只处理 `L−P` 个 token，注意力算 `A(L)−A(P)`。只把 `L−P` 当成一个新 prompt 会漏掉新 query 对缓存前缀的注意力。 [vLLM 的 Prefix Caching 文档](https://docs.vllm.ai/en/latest/features/automatic_prefix_caching/) |
| 实际推理的时延、功耗或物理执行量 | 需要块序列、KV 读写、batch 组成、kernel 的形状与效率，以及是否发生重算。相同 FLOPs 可以对应不同的 HBM 流量、padding 和调度开销。 [Sarathi-Serve §4.3](https://www.usenix.org/system/files/osdi24-agrawal.pdf#page=6) |

现有 CSV 只记录输入长度及次数，因此它的结果应读成**无跨请求前缀命中修正的 Prefill 算术需求**。用于比较 BF16、FP8、FP4 的工作量构成时，单纯切块不要求改动统计。要估计开启 prefix caching 和连续批处理后的端到端服务表现，就需要补采实际执行信息。

## 7. 结果能说明什么

这些数字回答的是每请求的 **Prefill 核心 GEMM 算术需求**。模型用 JSON 参数和长度直方图解析推导算子。它没有计入 decode、Softmax、归一化、访存、路由通信和实际 kernel 处理掩码或 padding 的额外执行量。P0 表示仓库模板设定的原始精度，P1–P5 表示设计探索情景。权重与激活分别使用的编码、累加精度以及迁移后的模型质量需要另有证据。DeepSeek 的 11 项模板是仓库近似，`max_context` 是实验扫描上限。其他实验要比较计算量时，应固定公式边界、精度情景和长度加权口径。 [项目建模边界](../doc/DSE_METHODOLOGY_AND_DESIGN.md#L94-L96)

本文使用 `microarch` 的 `c7c71a6` 工作树、Python 3.13.11、NumPy 2.2.6。复跑了三个 canonical 入口的 `observed` 和 `upper_edge`，在 `L=8192` 复核了算子和类别合计，并按精度汇总交叉表以核对 `weighted_work.csv`。实验配置读自当前工作树，包含本地预算改动。工作量计算只读取其中的模型、迁移、trace、上下文桶和情景配置。
