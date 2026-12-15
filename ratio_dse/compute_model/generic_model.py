"""从模型形状生成一次 Prefill 的核心算子记录，每条记录包含精度、形状和 FLOP。

repeated_transformer_block 将重复的 GQA + SwiGLU 层编译成 GEMM 模板。
保留旧 transformer 和手写 gemm_template 的读取接口。
"""
from dataclasses import dataclass, field
import json


# 迁移配置使用这些角色名称为一组算子设置计算精度。
# 新版统一模板使用 ffn / attn_proj / attn_core；保留 ffn_routed / ffn_shared / head_ctrl 以向后兼容。
STANDARD_ROLES = ('ffn', 'ffn_routed', 'ffn_shared', 'attn_proj', 'attn_core', 'head_ctrl')


@dataclass(frozen=True)
class GemmTemplateConfig:
    """保存声明式模型的算子条目，每条包含公式、形状、精度和重复次数。"""

    name: str
    max_context: int
    operators: tuple
    native_context: int | None = None
    context_extension: str | None = None
    precisions: dict = field(default_factory=dict)


def context_mode(seq_len, config):
    """不截断或跳过超限请求，确保每个模型都覆盖同一组长度。"""
    if type(seq_len) is not int or not 1 <= seq_len <= config.max_context:
        raise ValueError(f'{config.name}: length {seq_len} outside [1, {config.max_context}]')
    if seq_len > (config.native_context or config.max_context):
        return config.context_extension
    return 'native'


def dim(obj, key):
    value = obj.get(key)
    if type(value) is not int or value < 1:
        raise ValueError(f'{key} must be a positive integer, got {value!r}')
    return value


def _context_limits(raw):
    limit = dim(raw, 'max_context')
    native = dim(raw, 'native_context') if 'native_context' in raw else limit
    extension = raw.get('context_extension')
    if native > limit or (native < limit and (not isinstance(extension, str) or not extension.strip())):
        raise ValueError('Require native_context <= max_context and a named extension above native')
    return dict(max_context=limit, native_context=native, context_extension=extension)


def load_block_config(raw):
    """同构层只展开一次。每个线性层保留独立的 K、N 和精度覆盖入口。"""
    if 'lm_head' in raw:
        dim(raw['lm_head'], 'vocab_size')
        if raw['lm_head'].get('positions', 'last') != 'last':
            raise ValueError('Only last-position lm_head metadata is supported')

    layers = dim(raw, 'num_layers')
    hidden = dim(raw, 'hidden_size')
    attention, ffn = raw['attention'], raw['ffn']
    heads = dim(attention, 'num_attention_heads')
    kv_heads = dim(attention, 'num_key_value_heads')
    head_dim = dim(attention, 'head_dim')
    if attention['type'] != 'causal_gqa' or heads % kv_heads:
        raise ValueError('Expected causal_gqa with query heads divisible by KV heads')
    operators = []

    def add(name, role, formula='dense', **shape):
        operators.append(dict(name=name, role=role, formula=formula, layers=layers,
                              precision=raw.get('default_precision', 'BF16'), **shape))

    # Q 的宽度由头数与 head_dim 决定，可能与 hidden_size 不同。
    for proj, count in [('q', heads), ('k', kv_heads), ('v', kv_heads)]:
        add(f'attn.{proj}_proj', 'attn_proj', k=hidden, n=count * head_dim)
    add('attn', 'attn_core', 'causal_attn', heads=heads, head_dim=head_dim)
    add('attn.o_proj', 'attn_proj', k=heads * head_dim, n=hidden)

    if ffn['type'] == 'dense_swiglu':
        prefix, role, top_k = 'mlp', 'ffn', 1
        width = dim(ffn, 'intermediate_size')
    elif ffn['type'] == 'routed_swiglu':
        prefix, role, top_k = 'routed', 'ffn_routed', dim(ffn, 'top_k')
        experts = dim(ffn, 'num_experts')
        if top_k > experts:
            raise ValueError('top_k exceeds num_experts')
        add('moe.router', 'head_ctrl', k=hidden, n=experts)
        width = dim(ffn, 'moe_intermediate_size')
    else:
        raise ValueError(f"Unsupported FFN type {ffn['type']!r}")
    for proj, k, n in [('gate', hidden, width), ('up', hidden, width), ('down', width, hidden)]:
        add(f'{prefix}.{proj}', role, k=k, n=n, top_k=top_k)

    return GemmTemplateConfig(name=raw['name'], operators=tuple(operators),
                              precisions=raw.get('default_precisions', {}), **_context_limits(raw))


def load_legacy_block(raw):
    """将旧版同构 transformer 输入送入同一条展开路径。"""
    if raw.get('num_shared_experts') or raw.get('first_k_dense_replace') or not raw.get('causal', True):
        raise ValueError('Only repeated causal blocks are supported. Use explicit gemm_template for other layers.')
    heads = dim(raw, 'num_attention_heads')
    attention = dict(type='causal_gqa', num_attention_heads=heads,
                     num_key_value_heads=raw.get('num_kv_heads', heads),
                     head_dim=raw.get('head_dim', raw['hidden_size'] // heads))
    if raw.get('num_routed_experts'):
        ffn = dict(type='routed_swiglu', num_experts=raw['num_routed_experts'],
                   top_k=raw['num_active_experts'], moe_intermediate_size=raw['moe_intermediate_size'])
    else:
        ffn = dict(type='dense_swiglu', intermediate_size=raw['intermediate_size'])
    precisions = {('attn.' + k if k.endswith('_proj') else k): v
                  for k, v in raw.get('default_precisions', {}).items() if k != 'lm_head'}
    return load_block_config(dict(raw, attention=attention, ffn=ffn, default_precisions=precisions))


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
        for key in ('m', 'n', 'k', 'top_k', 'token_mult', 'layers', 'repeat', 'heads', 'head_dim',
                    'chunk_size', 'window', 'topk', 'kv_compress'):
            if key in op:
                dim(op, key)
    return GemmTemplateConfig(
        name=raw.get('model') or raw.get('name') or path.stem,
        operators=tuple(ops),
        **_context_limits(raw),
    )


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
    context_mode(seq_len, config)
    operators = []
    for operator_index, spec in enumerate(config.operators):
        if spec['name'] == 'lm_head':
            continue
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
                'phase': 'prefill', 'segment': 'template', 'template_index': operator_index, 'batch': 1,
                'kernel': f"{spec['name']}.intra_qk", 'role': spec['role'], 'precision': spec['precision'],
                'm': seq_len, 'n': chunk_size, 'k': head_dim, 'repeat': total_repeat, 'flops': intra_flops,
            })
            operators.append({
                'phase': 'prefill', 'segment': 'template', 'template_index': operator_index, 'batch': 1,
                'kernel': f"{spec['name']}.intra_pv", 'role': spec['role'], 'precision': spec['precision'],
                'm': seq_len, 'n': head_dim, 'k': chunk_size, 'repeat': total_repeat, 'flops': intra_flops,
            })
            operators.append({
                'phase': 'prefill', 'segment': 'template', 'template_index': operator_index, 'batch': 1,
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
                # 两项各用有效配对计算 FLOP。PV 取整段上下文为代表 K。
                for suffix, cols, reduction in [('qk', n, head_dim), ('pv', head_dim, n)]:
                    operators.append(dict(
                        phase='prefill', segment='template', template_index=operator_index, batch=1,
                        kernel=f"{spec['name']}.{suffix}", role=spec['role'], precision=spec['precision'],
                        m=m, n=cols, k=reduction, repeat=total_repeat,
                        heads=heads, pairs_per_head=pairs, flops=single_flops,
                    ))
                continue
            k = head_dim
            flops = single_flops * qk_pv_count

        else:
            raise ValueError(f'Unsupported formula {formula!r} for operator {spec["name"]}')

        operators.append({
            'phase': 'prefill',
            'segment': 'template',
            # 模板的一行可代表多层，这里记录的是模板条目下标。
            'template_index': operator_index,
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
    if config.precisions:
        unknown = set(config.precisions) - {op['kernel'] for op in operators}
        if unknown:
            raise ValueError(f'Unknown precision overrides: {sorted(unknown)}')
        for op in operators:
            op['precision'] = config.precisions.get(op['kernel'], op['precision'])
    return operators
