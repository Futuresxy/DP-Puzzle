# 模型与精度输入

先从 [Dense 模板](models/qwen3_32b.json) 或 [MoE 模板](models/qwen3_30b_a3b.json) 复制一份 JSON。两者都用 `repeated_transformer_block`，均把一类同构 GEMM 的多层计算合并为一条记录。模型描述原生形状和精度，情景文件描述角色迁移，硬件表提供 K 和预算参数。

| 字段 | 含义 |
|---|---|
| `num_layers`、`hidden_size` | 重复层数 L、隐藏宽度 D |
| `attention.type = causal_gqa` | 给出查询头数 H、KV 头数 J 和每头宽度 d。要求 H 能整除分配到 J 组，显式填写 d |
| `ffn.type = dense_swiglu` | `intermediate_size` 给出中间宽度 F |
| `ffn.type = routed_swiglu` | `moe_intermediate_size` 给出单专家 F，`num_experts` 给出总专家数 E，`top_k` 给出每 token 的激活数 |
| `attention.precisions` | 分别设置 `q_proj`、`k_proj`、`v_proj`、`o_proj`、`qk`、`pv` 的初始计算精度 |
| `ffn.precisions` | 设置 `gate`、`up`、`down` 的初始计算精度。MoE 另支持 `router` |
| `native_context`、`max_context` | 原生上限和分析上限。省略前者时取后者。两者不同时须填写 `context_extension` |
| `lm_head` | 可选的 `vocab_size` 与 `positions = last` 元数据。当前分析跳过该项 |

[32B 结构参数](https://huggingface.co/Qwen/Qwen3-32B/blob/main/config.json) 与 [30B-A3B 结构参数](https://huggingface.co/Qwen/Qwen3-30B-A3B/blob/main/config.json) 分别对应两份 JSON。上下文采用 [32B 模型卡](https://huggingface.co/Qwen/Qwen3-32B) 和 [30B-A3B 模型卡](https://huggingface.co/Qwen/Qwen3-30B-A3B) 的口径。原生至 32,768，扩展至 131,072。YaRN 通过调整旋转位置编码支持更长的上下文，这里只标注场景，未执行位置编码或验证扩展效果。

## 算子与精度

| 名称 | 角色 | M | N | K |
|---|---|---:|---:|---:|
| attn.q_proj | attn_proj | S | H d | D |
| attn.k_proj、attn.v_proj | attn_proj | S | J d | D |
| attn.qk | attn_core | S | S | d |
| attn.pv | attn_core | S | d | S |
| attn.o_proj | attn_proj | S | D | H d |
| mlp.gate、mlp.up | ffn | S | F | D |
| mlp.down | ffn | S | D | F |
| moe.router | head_ctrl | S | E | D |
| routed.gate、routed.up | ffn_routed | S × top_k | F | D |
| routed.down | ffn_routed | S × top_k | D | F |

QK 和 PV 的 M/N/K 给出每头的逻辑形状。两项各自只计每头 S(S+1)/2 个有效配对。MoE 的 M 是专家分派后的合计行数。Router 每个 token 计算一次，不能乘 top_k。

在 `attention` 中写入 `"precisions": {"qk": "TF32", "pv": "FP16"}` 即可分别指定 QK 和 PV。模块内设置优先于旧版顶层 `default_precisions`，未指定的算子沿用 `default_precision`，缺省为 BF16。

[精度策略](migrations/quantization_recipes.json) 按文件顺序继承 `parent`，在 `changes` 中按角色指定目标计算格式。默认 Q0 保留上述设置，Q2 将两项映射到 FP8。开启 `monotonic` 后，已有的更低位宽保留。

| 情景 | FFN / 专家 | Q/K/V/O 投影 | QK 和 PV | MoE Router |
|---|---|---|---|---|
| Q0 | BF16 | BF16 | BF16 | BF16 |
| Q1 | FP8 | FP8 | BF16 | BF16 |
| Q2 | FP8 | FP8 | FP8 | BF16 |
| Q3 | FP4 | FP8 | FP8 | BF16 |
| Q4 | FP4 | FP4 | FP8 | BF16 |
| Q5 | FP4 | FP4 | FP4 | BF16 |

此表适用于两份默认模型。档位表示假设的 GEMM 计算精度，未验证权重、激活、累加器和量化误差。具体功耗参考模式见 [建模说明](../doc/DSE_METHODOLOGY_AND_DESIGN.md)。

## 兼容边界

旧 `transformer` 格式的因果同构层也经同一条路径展开。含共享专家、前置稠密层或非因果注意力的旧结构需要显式 `gemm_template`。

[DeepSeek-V4.1-Flash 旧模板](models/deepseek_v41_simplified.json) 已人工列出算子。[解析器](../compute_model/generic_model.py) 中的 `_special_attention` 读取窗口、稀疏 Top-K 和压缩比例并代入既有公式。输出照常按角色应用精度策略。该接口尚未自动拆解 DeepSeek 原始结构，具体的压缩、稀疏选择和投影 K 待后续核验。[历史拆解说明](../doc/deepseek-v41-prefill-gemm-walkthrough.md)、Trace 数据与 P0–P5 文件只用于追溯早期材料。
