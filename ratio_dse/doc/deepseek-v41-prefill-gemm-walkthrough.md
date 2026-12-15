# DeepSeek-V4.1-Flash Prefill GEMM 与 11 项 JSON 模板

> 历史简化模板说明。当前默认实验仅展开两种 Qwen3 结构，本文数值与 LM Head 口径供后续重审。

对图中的 DeepSeek-V4.1-Flash，仓库用 11 条公式估算一次文本 Prefill 的主要矩阵乘加。**每条公式代表一组可以合计的运算**，例如把 20 层中相同形状的 Q 投影乘以 20，把 MoE 的专家调用合计成 $6L$ 行。对单请求、无前缀缓存、$L=1{,}048{,}576$ token 的 Prefill，模板算出 **23.992121 PFLOP**，Git 历史中的逐层 GEMM 账本算出 **24.933813 PFLOP**。模板按逐层账本为分母低估 **3.78%**。本文的 FLOP 数均按 $1\ \mathrm{MAC}=2\ \mathrm{FLOP}$ 计。 [当前 JSON](../workloads/models/deepseek_v41_simplified.json) · [官方结构图 Figure 3](https://arxiv.org/html/2609.19969v1#S2.F3)

## 1. 从结构图读出哪些层要算

按图从下往上读，左侧 **Causal Encoder** 先经过两层纯滑窗注意力（SWA）的 Transformer block，再经过三组 CSA2 block。每组六层，第一层是 **Full**，生成压缩全局 KV 和索引器 K，并为各 query 计算 Top-K 索引。其余五层是 **Reuse**，复用该组的全局 KV 和 Top-K 索引。每一层仍要计算自己的主 Q、本层 SWA KV、注意力输出和 MoE。全长投影、全局主注意力和索引打分因此各有一个层数。

| 图中的结构 | 层数 | JSON 里的主要计法 |
| --- | ---: | --- |
| 整个 encoder | $2+3(1+5)=20$ | 每层的 MoE、主 Q 投影、输出投影、SWA 的 QK 和 PV |
| Encoder 的 CSA2 层 | $3(1+5)=18$ | 每层都要对 Top-K 选出的条目做主注意力，因此 `attn_global_qkpv.layers = 18` |
| Encoder 的 Full 层 | $3\times1=3$ | `index_full_qk.layers = 3`，对应零基层号 2、8、14 |

图里 `CSA2(2, Full)` 的 2 表示每两个 token 压缩成一条全局 KV，右侧 `CSA2(1, ...)` 的 1 表示一条 token 对应一条全局 KV。右侧 decoder 共 20 层，由一组 `1 Full + 3 Reuse` 和四组 `1 Reindex + 3 Reuse` 组成。Reindex 层利用图中的 Candidate Pool 重新打分并选择 Top-K，复用已有的主 KV 与索引器 K。 [官方报告 §2.1–2.3](https://arxiv.org/html/2609.19969v1#S2.SS1) · [固定版本官方配置](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash/blob/dba1be0a40aa45a94ad051997016db3960a90277/inference/config.json)

在报告描述的 Causal Encoder–Decoder（CED）Prefill 中，decoder 的 Full 层从 encoder 最后一层的整段隐状态构建全局 KV。为准备 decoder 的 SWA 状态，20 层 decoder 回放最后 128 个 prompt token。这样，主投影和 MoE 的全长计算主要来自左侧 20 层。历史逐层账本单独计入 decoder 缓存构建和回放，当前模板没有这两段的独立条目。本文约定纯文本请求，视觉编码器和 DSpark 推测解码在评价范围之外。图中 Engram 和 Single-Pass mHC 的部分矩阵投影则在逐层账本中有记录。 [官方 CED](https://arxiv.org/html/2609.19969v1#S2.SS2) · [Decoder SWA Bounded Replay](https://arxiv.org/html/2609.19969v1#S3.SS2.SSS2)

## 2. `token_mult`、`n`、`k` 和 `repeat` 如何确定

普通线性投影可以写成 $X_{M\times K}W_{K\times N}=Y_{M\times N}$。每个输出元素对 $K$ 个元素做乘加，计算量为 $2MNK$ FLOP。JSON 用形状字段和重复次数字段描述这笔工作量。

- **$M$** 是要处理的输入行数。当前模板按 batch=1 计。`dense` 取 $M=L\times\texttt{token\_mult}$，未写 `token_mult` 时取 1。`fixed_dense` 直接取 JSON 的 `m`。
- **$K$** 是输入特征维度，也就是乘加的归约维度。**$N$** 是输出特征维度。代码中的 `k` 和 `n` 就是这两个数。
- **`repeat`** 是每层有多少份等 FLOP 的矩阵乘，**`layers`** 是这套运算出现多少层。代码最终乘上两者。输出账本的 `repeat` 字段已含 `layers`。
- **`role` 和 `precision`** 决定工作量记入哪类算子、哪档精度，后续精度迁移也按这些字段归类。$2MNK$ 的整数计数取决于形状。 [模板执行代码](../compute_model/generic_model.py#L255-L310) · [精度迁移与汇总](../compute_model/workload.py#L93-L141)

### Routed MoE FFN 的完整推导

官方配置里，隐状态宽度为 $d=5120$，专家的中间宽度为 $f=2304$，有 384 个 routed experts，每个 token 激活其中 **6 个**。单个 SwiGLU 专家对分到它的 $M_e$ 行执行三次线性投影。 [官方配置](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash/blob/dba1be0a40aa45a94ad051997016db3960a90277/inference/config.json) · [官方 Expert 实现](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash/blob/dba1be0a40aa45a94ad051997016db3960a90277/inference/model.py)

| 专家内投影 | 输入宽度 $K$ | 输出宽度 $N$ | FLOP |
| --- | ---: | ---: | ---: |
| gate | 5120 | 2304 | $2M_e\times5120\times2304$ |
| up | 5120 | 2304 | $2M_e\times5120\times2304$ |
| down | 2304 | 5120 | $2M_e\times2304\times5120$ |

down 的输入和输出宽度与 gate/up 对调，乘积 $NK$ 相同。因此，只要目标是加总乘加，三项就可以写成一个代表形状 `n=2304, k=5120`，再乘 `repeat=3`。逐项导出真实 GEMM 形状时仍需分别写 down 的 `n=5120, k=2304`。同理，即使专家负载不均，只要每个 token 路由到 6 个专家且专家形状一致，忽略硬件 padding 之后，各专家的有效行数之和就是 $\sum_e M_e=6L$。这就是 `token_mult: 6` 的来历。

```json
{
  "name": "moe_routed_ffn",
  "role": "ffn_routed",
  "precision": "FP8",
  "layers": 20,
  "formula": "dense",
  "token_mult": 6,
  "n": 2304,
  "k": 5120,
  "repeat": 3
}
```

代入 $L=1{,}048{,}576$，得到 $2(6L)\times2304\times5120\times3\times20=8{,}906{,}044{,}184{,}985{,}600$ FLOP，即 **8.906044 PFLOP**。每层另有 1 个共享专家，对所有 $L$ 行计算同样的三次投影，所以 `moe_shared_ffn` 省略 `token_mult`，得到 **1.484341 PFLOP**。这里的 `FP8` 是 DSE 的执行档位。历史账本将 routed expert 的 `W4A8` 和 shared expert 的 `W8A8` 都记入这一档，并另存操作数格式。专家分桶、通信和对齐开销需要后端执行信息。 [MoE 模板两行](../workloads/models/deepseek_v41_simplified.json#L6-L7) · [历史逐层模型](https://github.com/Futuresxy/DP-Puzzel/blob/09c88eae286367c3374cd76e2f5eca75bd51e44f/ratio_dse/dse/deepseek_v41.py#L204-L225)

### 主 Q、KV、O 和 LM Head 的形状

官方主注意力有 64 个 query heads，单 head 宽度 512。主 Q 先经过宽度为 1280 的低秩瓶颈，再展开为 $64\times512=32768$ 维。注意力输出沿 head 方向分成 $8$ 组，每组 $32768/8=4096$ 维。每组先投影到 1024 维，8 组拼成 8192 维，再投影回 5120 维。KV 使用共享的 512 维 latent。 [官方结构参数 §4.2.1](https://arxiv.org/html/2609.19969v1#S4.SS2.SSS1) · [官方 Attention 实现](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash/blob/dba1be0a40aa45a94ad051997016db3960a90277/inference/model.py)

| JSON 算子 | 每次输入 → 输出 | 字段来自哪里 |
| --- | --- | --- |
| `attn_q_down` | $5120\to1280$ | `k=5120` 是隐状态宽度，`n=1280` 是 Q 压缩维度 |
| `attn_q_up` | $1280\to32768$ | `k=1280`，`n=64×512=32768` |
| `attn_o_group` | 每组 $4096\to1024$ | `k=(64×512)/8=4096`，`n=1024`，`repeat=8` |
| `attn_o_final` | $8192\to5120$ | `k=8×1024=8192`，`n=5120` |
| `attn_kv_reuse` | $5120\to512$ | `k=5120`，`n=512`，模板将这项乘 `layers=5` |
| `lm_head` | $5120\to129280$ | `k=5120`，`n=129280` 是词表大小，`m=1` 对应第一个生成 token 所需的最后一个 prompt 位置的 logits |

前四项对每层的 $L$ 个 token 计算，均取 `layers=20`。例如 `attn_q_up` 是 $2L\times1280\times32768\times20=1.759219$ PFLOP。`attn_kv_reuse` 的形状可由官方维度得到，**`layers=5` 是当前模板的近似记账**。官方每个 encoder 层都生成本层 SWA KV，三层 Full 还需要单独生成压缩的全局 KV，因此逐层账本会把这些投影分别列出。 [模板对应行](../workloads/models/deepseek_v41_simplified.json#L8-L16) · [CSA2 的 Full 与 Reuse](https://arxiv.org/html/2609.19969v1#S2.SS3.SSS1)

## 3. SWA、全局稀疏注意力和索引器怎样计数

对冷启动的 1M token Prefill，**encoder 每层先为整段 token 生成主 Q 和本层 SWA KV**。生成 Q/KV 的投影按 $M=L$ 计。后续做注意力时，滑窗限制每个 query 可见的 KV 数。每个 token 都有自己的窗口，已生成的 KV 可以给相邻 query 直接使用。 [官方 Attention 实现](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash/blob/dba1be0a40aa45a94ad051997016db3960a90277/inference/model.py)

设 $U$ 是单个 head 在一层里处理的有效 query–key 配对数，头数为 $H$，每头宽度为 $d_h$。一项 QK 用 $2Hd_hU$ FLOP，PV 再用 $2Hd_hU$ FLOP。模板用 `qk_pv_mult=2`（默认）表示两项都计，索引器只打分时用 1。

### SWA 核心对应 `attn_swa_qkpv`

从第一个 token 开始，能看的位置数依次为 $1,2,\ldots,127,128,128,\ldots$。把各位置的可见条目数相加，就得到一个 head 需要处理的配对数。

$$
U_{\mathrm{SWA}}(L)=\sum_{t=1}^{L}\min(t,128)
=128L-\frac{128\times127}{2}\quad (L\ge128).
$$

在 $L=1{,}048{,}576$ 时，每层每头有 **134,209,600** 对。乘 $2\times64\times512\times2\times20$ 得到 **0.351822 PFLOP**。这对应 JSON 的 `formula=swa_attn`、`window=128`、`heads=64`、`head_dim=512`、`layers=20`。 [滑窗配对函数](../compute_model/generic_model.py#L244-L252)

### 选完 Top-K 的主注意力对应 `attn_global_qkpv`

18 个 CSA2 encoder 层都要执行这项计算。更细的逐层公式按压缩比 2 数可见条目，第 $t$ 个 query 最多从 $\lfloor t/2\rfloor$ 个已完成的压缩条目里选 512 个，因此 $U=\sum_t\min(512,\lfloor t/2\rfloor)$。当前模板复用滑窗的配对函数，近似成 $\sum_t\min(512,t)$，于是直接写 `formula=sparse_attn`、`topk=512`、`heads=64`、`head_dim=512`、`layers=18`。1M 时两种公式的配对数分别是 **536,608,768** 和 **536,740,096**。序列后面的绝大多数 query 在两种公式里都达到 512 上限，因此差异主要来自序列开头。模板此项得到 **1.266329 PFLOP**。 [配对分支](../compute_model/generic_model.py#L275-L291) · [官方 CSA2](https://arxiv.org/html/2609.19969v1#S2.SS3)

### Top-K 之前的打分对应 `index_full_qk`

在三层 Full encoder 层中，索引器要先给全部因果可见的压缩条目打分，再选出最多 512 项交给主注意力。索引器有自己的一组维度，`heads=32`、`head_dim=128`。逐层账本按 $\sum_t\lfloor t/2\rfloor$ 计算有效打分配对。简化模板先求原始因果配对总数，再除以压缩比并向下取整。

$$
U_{\mathrm{index}}(L)=\left\lfloor\frac{L(L+1)/2}{2}\right\rfloor,\qquad
F_{\mathrm{index}}=2\times32\times128\times U_{\mathrm{index}}\times3.
$$

对应 `formula=causal_attn`、`kv_compress=2`、`qk_pv_mult=1` 和 `layers=3`。1M 时模板的 $U_{\mathrm{index}}$ 为 **274,878,169,088**，得到 **6.755406 PFLOP**。这个二次项约占模板总量的 **28.2%**，是长上下文计数里必须保留的一项。官方公开参考实现的 `einsum` 先做矩形索引打分，再加因果 mask。本文和历史账本的默认模式按有效配对计算，部署 kernel 实际执行的 FLOP 还取决于后端是否跳过无效块。 [官方 Indexer 实现](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash/blob/dba1be0a40aa45a94ad051997016db3960a90277/inference/model.py) · [历史有效配对与矩形计数选项](https://github.com/Futuresxy/DP-Puzzel/blob/09c88eae286367c3374cd76e2f5eca75bd51e44f/ratio_dse/dse/deepseek_v41.py#L235-L250)

## 4. 1M token 时 11 条公式的结果

| JSON 条目 | 模板形状或计数规则 | PFLOP |
| --- | --- | ---: |
| `moe_routed_ffn` | $M=6L,\ N=2304,\ K=5120,\ 3\times20$ | 8.906044 |
| `moe_shared_ffn` | $M=L,\ N=2304,\ K=5120,\ 3\times20$ | 1.484341 |
| `attn_q_down` | $M=L,\ N=1280,\ K=5120,\ 20$ 层 | 0.274878 |
| `attn_q_up` | $M=L,\ N=32768,\ K=1280,\ 20$ 层 | 1.759219 |
| `attn_o_final` | $M=L,\ N=5120,\ K=8192,\ 20$ 层 | 1.759219 |
| `attn_o_group` | $M=L,\ N=1024,\ K=4096,\ 8\times20$ | 1.407375 |
| `attn_kv_reuse` | $M=L,\ N=512,\ K=5120,\ 5$ 次 | 0.027488 |
| `attn_swa_qkpv` | 窗口 128，64 头、每头 512，QK+PV，20 层 | 0.351822 |
| `attn_global_qkpv` | Top-K 512，64 头、每头 512，QK+PV，18 层 | 1.266329 |
| `index_full_qk` | 压缩比 2，32 头、每头 128，QK，3 层 | 6.755406 |
| `lm_head` | $M=1,\ N=129280,\ K=5120$ | 0.000001324 |
| **总量** | **23,992,121,055,248,384 FLOP** | **23.992121** |

## 5. 3.78% 的差异来自哪里

压缩表示本身保留了乘数，省掉的是逐层重复列行。以 1M 为例，**MoE 两项 10.390 PFLOP、主 Q/O 投影四项 5.201 PFLOP、索引器 QK 6.755 PFLOP**，三组已经占模板总量约 **93.1%**。其中 MoE、主 Q/O 的主要全长算术项通过相同形状合并，索引器则保留了三次随长度二次增长的全局打分。历史 CSV 有 **8,294 行**，覆盖 11 个测试长度，每个长度有 **754 行**逐层记录。当前模板只给每个长度生成 11 行。两者差异来自少计的算子和公式近似，行数差距主要来自相同运算的聚合粒度。 [历史逐层账本](https://github.com/Futuresxy/DP-Puzzel/blob/09c88eae286367c3374cd76e2f5eca75bd51e44f/ratio_dse/dse/inputs/deepseek_v41_prefill_operators.csv) · [当前展开实现](../compute_model/generic_model.py#L255-L310)

下表用同一个 1M 冷启动文本请求对比。相对误差定义为 $(\text{模板}-\text{逐层})/\text{逐层}$。

| 对比口径 | 模板（PFLOP） | 逐层（PFLOP） | 相对误差 |
| --- | ---: | ---: | ---: |
| 逐层账本计入的全部 GEMM，含 FP32 | 23.992121 | 24.933813 | **−3.78%** |
| DSE 使用的 BF16、FP8、FP4 三档 | 23.992121 | 24.777116 | **−3.17%** |

全口径相差 **0.941692 PFLOP**。按逐层账本减模板去逐项对账，差值主要集中在以下部分。

| 净差来源 | 差值（PFLOP） | 形状或调度原因 |
| --- | ---: | --- |
| Engram 投影 | 0.659707 | 图上左侧的 Engram 在两个 encoder 层中各做 $6144\to25600$ 的投影。6144 来自 $(4-1)\times8\times256$，25600 来自 $(4+1)\times5120$。模板省掉这一项，约占全口径差额的 70% |
| 逐层账本中的 FP32 项 | 0.156697 | 主要是 MoE router、mHC 投影和 FP32 全局 KV 压缩相关投影。逐层账本还把极小的 LM Head 归为 FP32，模板将它归为 BF16 |
| 非 FP32 的 KV 投影净差 | 0.087974 | 逐层账本单列 SWA KV 和 decoder 的非 FP32 全局 KV 构建，再扣掉模板的 `attn_kv_reuse` |
| 索引器的 Q、K 和头权重投影 | 0.034367 | 模板保留了索引器的 QK 打分，逐层账本还计入生成打分输入的投影 |
| 其余净差 | 0.002947 | 包括尚未计入上面各行的 decoder 回放工作、配对公式近似和 LM Head 精度归类 |

逐层账本单列的 decoder 缓存构建与末尾回放分别为 **0.005635 PFLOP** 和 **0.003300 PFLOP**，已包含在对账中。1M 时最大的误差来源是 Engram 投影。 [历史逐层模型的算子清单](https://github.com/Futuresxy/DP-Puzzel/blob/09c88eae286367c3374cd76e2f5eca75bd51e44f/ratio_dse/dse/deepseek_v41.py#L204-L251) · [Prefill 的 encoder、缓存构建与回放分段](https://github.com/Futuresxy/DP-Puzzel/blob/09c88eae286367c3374cd76e2f5eca75bd51e44f/ratio_dse/dse/deepseek_v41.py#L276-L299)

单条 1M 请求与整个 trace 的加权均值是两种输入口径。按仓库实际的 11 个桶上界与 2,047 个请求复算，模板与逐层账本的 **三档精度加权均值**分别为 **2,498.698** 和 **2,599.143 TFLOP/请求**，相差 **−3.86%**。这对应项目方法文档里约 −3.9% 的说法。两处误差都衡量算术账本的接近程度，实际 kernel 执行时间和 TTFT 还取决于稀疏实现、pad、通信和内存访问。 [方法文档原记录](DSE_METHODOLOGY_AND_DESIGN.md#L104) · [Trace 分桶和 FLOP 加权](../compute_model/workload.py#L107-L148)

## 6. 从仓库根目录复算

下面的命令用当前代码展开 11 项 JSON，用 Git 提取的历史 CSV 做对比。逐层账本对应项目提交 `09c88ea`，其上游模型配置固定到 DeepSeek 官方 `dba1be0`。本次复核还执行了历史逐层计算器，确认 1M 的 754 行算子名称与 FLOP 和保存的 CSV 一致。以下代码运行估算器，无需加载模型权重。 [官方配置固定版本](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash/blob/dba1be0a40aa45a94ad051997016db3960a90277/inference/config.json)

```bash
PYTHONPATH=ratio_dse python3 -B - <<'PY'
import csv
import subprocess
from collections import Counter
from pathlib import Path

from compute_model.generic_model import load_template_config, template_prefill_work

length = 2**20
model_path = Path("ratio_dse/workloads/models/deepseek_v41_simplified.json")
template = template_prefill_work(length, load_template_config(model_path))
ledger = subprocess.check_output(
    ["git", "show", "09c88ea:ratio_dse/dse/inputs/deepseek_v41_prefill_operators.csv"],
    text=True,
)
reference = [
    row for row in csv.DictReader(ledger.splitlines())
    if int(row["context"]) == length
]

def totals_by_precision(rows):
    totals = Counter()
    for row in rows:
        totals[row["precision"]] += int(row["flops"])
    return totals

for name, rows in (("template", template), ("reference", reference)):
    totals = totals_by_precision(rows)
    all_work = sum(totals.values())
    print(name, len(rows), f"all={all_work / 1e15:.6f} PFLOP",
          f"H/Q/E={(all_work - totals['FP32']) / 1e15:.6f} PFLOP")
PY
```
