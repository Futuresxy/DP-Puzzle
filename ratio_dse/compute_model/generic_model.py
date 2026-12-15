"""从模型形状生成一次 Prefill 的核心算子记录，每条记录包含精度、形状和 FLOP。

transformer 根据统一的层配置逐层展开，例如 Qwen3-32B。
gemm_template 按 JSON 列出的算子公式计算，例如 DeepSeek 简化模板。
"""
from dataclasses import dataclass, field
import json


# 迁移配置使用这些角色名称为一组算子设置计算精度。
# 新版统一模板使用 ffn / attn_proj / attn_core；保留 ffn_routed / ffn_shared / head_ctrl 以向后兼容。
STANDARD_ROLES = ('ffn', 'ffn_routed', 'ffn_shared', 'attn_proj', 'attn_core', 'head_ctrl')

# 模型 JSON 可以按算子名称覆盖这里的原生精度。
DEFAULT_PRECISIONS = {
    'q_proj': 'BF16',
    'k_proj': 'BF16',
    'v_proj': 'BF16',
    'o_proj': 'BF16',
    'attn.qk': 'BF16',
    'attn.pv': 'BF16',
    'mlp.gate': 'BF16',
    'mlp.up': 'BF16',
    'mlp.down': 'BF16',
    'routed.gate': 'BF16',
    'routed.up': 'BF16',
    'routed.down': 'BF16',
    'shared.gate': 'BF16',
    'shared.up': 'BF16',
    'shared.down': 'BF16',
    'lm_head': 'BF16',
}

# 通用 Transformer 生成的算子名称在这里归入标准角色。
KERNEL_ROLES = {
    'q_proj': 'attn_proj',
    'k_proj': 'attn_proj',
    'v_proj': 'attn_proj',
    'o_proj': 'attn_proj',
    'attn.qk': 'attn_core',
    'attn.pv': 'attn_core',
    'mlp.gate': 'ffn_routed',
    'mlp.up': 'ffn_routed',
    'mlp.down': 'ffn_routed',
    'routed.gate': 'ffn_routed',
    'routed.up': 'ffn_routed',
    'routed.down': 'ffn_routed',
    'shared.gate': 'ffn_shared',
    'shared.up': 'ffn_shared',
    'shared.down': 'ffn_shared',
    'lm_head': 'head_ctrl',
}


@dataclass(frozen=True)
class TransformerConfig:
    """dataclass 根据这些字段生成构造函数。frozen=True 固定字段绑定。"""

    name: str
    max_context: int
    num_layers: int
    hidden_size: int
    num_attention_heads: int
    num_kv_heads: int
    head_dim: int
    intermediate_size: int
    vocab_size: int = 0
    num_routed_experts: int = 0
    num_active_experts: int = 0
    moe_intermediate_size: int = 0
    num_shared_experts: int = 0
    shared_intermediate_size: int = 0
    first_k_dense_replace: int = 0
    causal: bool = True
    precisions: dict = field(default_factory=lambda: dict(DEFAULT_PRECISIONS))


@dataclass(frozen=True)
class GemmTemplateConfig:
    """保存声明式模型的算子条目，每条包含公式、形状、精度和重复次数。"""

    name: str
    max_context: int
    operators: tuple


def load_generic_config(path):
    raw = json.loads(path.read_text())
    precisions = dict(DEFAULT_PRECISIONS)
    precisions.update(raw.get('default_precisions', {}))
    hidden_size = int(raw['hidden_size'])
    query_heads = int(raw['num_attention_heads'])
    # head_dim 有时与 hidden_size / query_heads 不同，优先读取模型给出的值。
    inferred_head_dim = hidden_size // query_heads
    head_dim = int(raw.get('head_dim', inferred_head_dim))
    return TransformerConfig(
        name=raw.get('name', path.stem),
        max_context=int(raw['max_context']),
        num_layers=int(raw['num_layers']),
        hidden_size=hidden_size,
        num_attention_heads=query_heads,
        num_kv_heads=int(raw.get('num_kv_heads', raw['num_attention_heads'])),
        head_dim=head_dim,
        intermediate_size=int(raw['intermediate_size']),
        vocab_size=int(raw.get('vocab_size', 0)),
        num_routed_experts=int(raw.get('num_routed_experts', 0)),
        num_active_experts=int(raw.get('num_active_experts', 0)),
        moe_intermediate_size=int(raw.get('moe_intermediate_size', raw['intermediate_size'])),
        num_shared_experts=int(raw.get('num_shared_experts', 0)),
        shared_intermediate_size=int(raw.get('shared_intermediate_size', raw['intermediate_size'])),
        first_k_dense_replace=int(raw.get('first_k_dense_replace', 0)),
        causal=bool(raw.get('causal', True)),
        precisions=precisions,
    )


def load_template_config(path):
    raw = json.loads(path.read_text())
    # 声明式模型直接列出算子所需字段，无需猜测层结构。
    ops = raw.get('operators', [])
    if not ops:
        raise ValueError(f'gemm_template requires a non-empty operators list: {path}')
    for op in ops:
        if op.get('role') not in STANDARD_ROLES:
            raise ValueError(f"Operator {op.get('name')} has invalid role {op.get('role')!r}; "
                             f"expected one of {STANDARD_ROLES}")
    return GemmTemplateConfig(
        name=raw.get('model') or raw.get('name') or path.stem,
        max_context=int(raw['max_context']),
        operators=tuple(ops),
    )


def _op(segment, layer_id, kernel, precision, m, n, k, repeat=1, role=None):
    # 矩阵乘输入为 [M, K] × [K, N]，每个输出元素做 K 次乘加。
    # 1 次乘加计 2 FLOP，repeat 表示同一形状重复计算的次数。
    flops = 2 * m * n * k * repeat
    return {
        'phase': 'prefill',
        'segment': segment,
        'layer_id': layer_id,
        'batch': 1,
        'kernel': kernel,
        'role': role or KERNEL_ROLES.get(kernel, 'head_ctrl'),
        'precision': precision,
        'm': m,
        'n': n,
        'k': k,
        'repeat': repeat,
        'flops': flops,
    }


def prefill_work(seq_len, config: TransformerConfig):
    """生成同构 Transformer 的逐层算子，每次处理一个长度为 seq_len 的请求。"""
    operators = []
    hidden = config.hidden_size
    query_heads = config.num_attention_heads
    head_dim = config.head_dim
    query_width = query_heads * head_dim
    kv_width = config.num_kv_heads * head_dim
    precisions = config.precisions

    # 因果注意力中，第 t 个 query 只看见前 t 个位置。
    # QK 和 PV 都按这些有效配对计 FLOP。矩阵形状仍记录逻辑尺寸。
    if config.causal:
        attention_pairs = seq_len * (seq_len + 1) // 2
    else:
        attention_pairs = seq_len * seq_len
    attention_flops = 2 * query_heads * attention_pairs * head_dim

    for layer_id in range(config.num_layers):
        layer = 'transformer'
        # 投影的 M 是 token 数，N 是投影输出宽度，K 是输入隐藏宽度。
        operators.append(_op(layer, layer_id, 'q_proj', precisions['q_proj'], seq_len, query_width, hidden))
        operators.append(_op(layer, layer_id, 'k_proj', precisions['k_proj'], seq_len, kv_width, hidden))
        operators.append(_op(layer, layer_id, 'v_proj', precisions['v_proj'], seq_len, kv_width, hidden))

        # QK 的 K 是 head_dim，PV 的 K 是序列长度。两个算子的有效 FLOP 相同。
        attention_shapes = [
            ('attn.qk', seq_len, head_dim),
            ('attn.pv', head_dim, seq_len),
        ]
        for kernel, n, k in attention_shapes:
            operators.append({
                'phase': 'prefill',
                'segment': layer,
                'layer_id': layer_id,
                'batch': 1,
                'kernel': kernel,
                'role': 'attn_core',
                'precision': precisions[kernel],
                'm': seq_len,
                'n': n,
                'k': k,
                'repeat': query_heads,
                'flops': attention_flops,
            })
        operators.append(_op(layer, layer_id, 'o_proj', precisions['o_proj'], seq_len, hidden, query_width))

        is_moe = config.num_routed_experts > 0 and layer_id >= config.first_k_dense_replace
        if not is_moe:
            # Dense FFN 两次升维（gate/up）和一次降维（down）。
            width = config.intermediate_size
            operators.append(_op(layer, layer_id, 'mlp.gate', precisions['mlp.gate'], seq_len, width, hidden))
            operators.append(_op(layer, layer_id, 'mlp.up', precisions['mlp.up'], seq_len, width, hidden))
            operators.append(_op(layer, layer_id, 'mlp.down', precisions['mlp.down'], seq_len, hidden, width))
        else:
            # MoE 只展开每个 token 会实际激活的路由专家。
            width = config.moe_intermediate_size
            active_experts = config.num_active_experts
            operators.append(_op(
                layer, layer_id, 'routed.gate', precisions['routed.gate'], seq_len, width, hidden,
                repeat=active_experts,
            ))
            operators.append(_op(
                layer, layer_id, 'routed.up', precisions['routed.up'], seq_len, width, hidden,
                repeat=active_experts,
            ))
            operators.append(_op(
                layer, layer_id, 'routed.down', precisions['routed.down'], seq_len, hidden, width,
                repeat=active_experts,
            ))
            if config.num_shared_experts > 0:
                # 每个 token 都经过共享专家，因此按其合计中间宽度计算。
                shared_width = config.shared_intermediate_size * config.num_shared_experts
                operators.append(_op(
                    layer, layer_id, 'shared.gate', precisions['shared.gate'], seq_len, shared_width, hidden,
                ))
                operators.append(_op(
                    layer, layer_id, 'shared.up', precisions['shared.up'], seq_len, shared_width, hidden,
                ))
                operators.append(_op(
                    layer, layer_id, 'shared.down', precisions['shared.down'], seq_len, hidden, shared_width,
                ))

    if config.vocab_size > 0:
        # 当前 Prefill 账本只给最后一个位置计算词表 logits，因此 M = 1。
        operators.append(_op(
            'lm_head', config.num_layers, 'lm_head', precisions['lm_head'], 1, config.vocab_size, hidden,
        ))
    return operators


def _capped_causal_pairs(seq_len, cap):
    """计算每个 query 最多访问 cap 个键时的有效配对总数。"""
    if seq_len <= cap:
        return seq_len * (seq_len + 1) // 2

    # 前 cap 个 query 形成下三角，剩余 query 每个访问 cap 个键。
    warmup_pairs = cap * (cap + 1) // 2
    remaining_pairs = (seq_len - cap) * cap
    return warmup_pairs + remaining_pairs


def template_prefill_work(seq_len, config: GemmTemplateConfig):
    """按 JSON 的公式逐条生成算子记录，层数和重复次数已经合入 FLOP。"""
    operators = []
    for operator_index, spec in enumerate(config.operators):
        formula = spec['formula']
        layers = int(spec.get('layers', 1))
        repeat = int(spec.get('repeat', 1))
        total_repeat = repeat * layers

        if formula in ('dense', 'fixed_dense'):
            # 普通 Dense 的 M 随 token 数变化（MoE 优先读取 top_k，兼容旧字段 token_mult），fixed_dense 的 M 由模板指定。
            if formula == 'dense':
                token_multiplier = int(spec.get('top_k', spec.get('token_mult', 1)))
                m = seq_len * token_multiplier
            else:
                m = int(spec.get('m', 1))
            n = int(spec['n'])
            k = int(spec['k'])
            flops = 2 * m * n * k * total_repeat

        elif formula == 'linear_attn':
            # Chunkwise 线性注意力（如 DeltaNet / GLA）：块内注意力 (QK/PV) + 块间状态读写。
            heads = int(spec['heads'])
            head_dim = int(spec['head_dim'])
            chunk_size = int(spec.get('chunk_size', 64))
            pairs = _capped_causal_pairs(seq_len, chunk_size)
            intra_flops = 2 * heads * head_dim * pairs * total_repeat
            state_flops = 2 * 2 * seq_len * heads * head_dim * head_dim * total_repeat
            operators.append({
                'phase': 'prefill', 'segment': 'template', 'layer_id': operator_index, 'batch': 1,
                'kernel': f"{spec['name']}.intra_qk", 'role': spec['role'], 'precision': spec['precision'],
                'm': seq_len, 'n': chunk_size, 'k': head_dim, 'repeat': total_repeat, 'flops': intra_flops,
            })
            operators.append({
                'phase': 'prefill', 'segment': 'template', 'layer_id': operator_index, 'batch': 1,
                'kernel': f"{spec['name']}.intra_pv", 'role': spec['role'], 'precision': spec['precision'],
                'm': seq_len, 'n': head_dim, 'k': chunk_size, 'repeat': total_repeat, 'flops': intra_flops,
            })
            operators.append({
                'phase': 'prefill', 'segment': 'template', 'layer_id': operator_index, 'batch': 1,
                'kernel': f"{spec['name']}.state", 'role': spec['role'], 'precision': spec['precision'],
                'm': seq_len, 'n': head_dim, 'k': head_dim, 'repeat': total_repeat * heads * 2, 'flops': state_flops,
            })
            continue

        elif formula in ('causal_attn', 'swa_attn', 'sparse_attn'):
            heads = int(spec['heads'])
            head_dim = int(spec['head_dim'])
            # 默认同时累计 QK 和 PV。只计算 QK 的索引器可填 1。
            qk_pv_count = int(spec.get('qk_pv_mult', 2))
            if formula == 'causal_attn':
                kv_compress = int(spec.get('kv_compress', 1))
                causal_pairs = seq_len * (seq_len + 1) // 2
                pairs = causal_pairs // kv_compress
                n = max(1, seq_len // kv_compress)
            else:
                cap_field = 'window' if formula == 'swa_attn' else 'topk'
                n = int(spec[cap_field])
                pairs = _capped_causal_pairs(seq_len, n)
            m = seq_len
            single_flops = 2 * heads * head_dim * pairs * total_repeat
            if qk_pv_count == 2:
                # 拆分为 QK (K=head_dim) 和 PV (K=有效上下文窗口 n)，总 FLOP 不变但各自 K 维度精确。
                operators.append({
                    'phase': 'prefill',
                    'segment': 'template',
                    'layer_id': operator_index,
                    'batch': 1,
                    'kernel': f"{spec['name']}.qk",
                    'role': spec['role'],
                    'precision': spec['precision'],
                    'm': m,
                    'n': n,
                    'k': head_dim,
                    'repeat': total_repeat,
                    'flops': single_flops,
                })
                operators.append({
                    'phase': 'prefill',
                    'segment': 'template',
                    'layer_id': operator_index,
                    'batch': 1,
                    'kernel': f"{spec['name']}.pv",
                    'role': spec['role'],
                    'precision': spec['precision'],
                    'm': m,
                    'n': head_dim,
                    'k': n,
                    'repeat': total_repeat,
                    'flops': single_flops,
                })
                continue
            k = head_dim
            flops = single_flops * qk_pv_count

        else:
            raise ValueError(f'Unsupported formula {formula!r} for operator {spec["name"]}')

        operators.append({
            'phase': 'prefill',
            'segment': 'template',
            # 模板的一行可代表多层，这里记录的是模板条目下标。
            'layer_id': operator_index,
            'batch': 1,
            'kernel': spec['name'],
            'role': spec['role'],
            'precision': spec['precision'],
            'm': m,
            'n': n,
            'k': k,
            'repeat': total_repeat,
            'flops': flops,
        })
    return operators
