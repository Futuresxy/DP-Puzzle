"""Generic Transformer/MoE and declarative GEMM-template prefill FLOPs generators."""
from dataclasses import dataclass, field
import json


STANDARD_ROLES = ('ffn_routed', 'ffn_shared', 'attn_proj', 'attn_core', 'head_ctrl')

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
    name: str
    max_context: int
    operators: tuple


def load_generic_config(path):
    raw = json.loads(path.read_text())
    prec = dict(DEFAULT_PRECISIONS)
    prec.update(raw.get('default_precisions', {}))
    head_dim = int(raw.get('head_dim', int(raw['hidden_size']) // int(raw['num_attention_heads'])))
    return TransformerConfig(
        name=raw.get('name', path.stem),
        max_context=int(raw['max_context']),
        num_layers=int(raw['num_layers']),
        hidden_size=int(raw['hidden_size']),
        num_attention_heads=int(raw['num_attention_heads']),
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
        precisions=prec,
    )


def load_template_config(path):
    raw = json.loads(path.read_text())
    ops = raw.get('operators', [])
    if not ops:
        raise ValueError(f'gemm_template requires a non-empty operators list: {path}')
    for op in ops:
        if op.get('role') not in STANDARD_ROLES:
            raise ValueError(f"Operator {op.get('name')} has invalid role {op.get('role')!r}; "
                             f"expected one of {STANDARD_ROLES}")
    return GemmTemplateConfig(
        name=raw.get('name', path.stem),
        max_context=int(raw['max_context']),
        operators=tuple(ops),
    )


def _op(segment, layer_id, kernel, precision, m, n, k, repeat=1, role=None):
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
    """Generate per-layer prefill GEMM & Attention operators for a standard Transformer/MoE."""
    ops = []
    h = config.hidden_size
    nh = config.num_attention_heads
    nkv = config.num_kv_heads
    hd = config.head_dim
    p = config.precisions
    attn_pairs = (seq_len * (seq_len + 1)) // 2 if config.causal else seq_len * seq_len

    for layer_id in range(config.num_layers):
        seg = 'transformer'
        ops.append(_op(seg, layer_id, 'q_proj', p['q_proj'], seq_len, nh * hd, h))
        ops.append(_op(seg, layer_id, 'k_proj', p['k_proj'], seq_len, nkv * hd, h))
        ops.append(_op(seg, layer_id, 'v_proj', p['v_proj'], seq_len, nkv * hd, h))
        ops.append({
            'phase': 'prefill', 'segment': seg, 'layer_id': layer_id, 'batch': 1,
            'kernel': 'attn.qk', 'role': 'attn_core', 'precision': p['attn.qk'],
            'm': seq_len, 'n': seq_len, 'k': hd, 'repeat': nh,
            'flops': 2 * nh * attn_pairs * hd,
        })
        ops.append({
            'phase': 'prefill', 'segment': seg, 'layer_id': layer_id, 'batch': 1,
            'kernel': 'attn.pv', 'role': 'attn_core', 'precision': p['attn.pv'],
            'm': seq_len, 'n': hd, 'k': seq_len, 'repeat': nh,
            'flops': 2 * nh * attn_pairs * hd,
        })
        ops.append(_op(seg, layer_id, 'o_proj', p['o_proj'], seq_len, h, nh * hd))

        is_moe = config.num_routed_experts > 0 and layer_id >= config.first_k_dense_replace
        if not is_moe:
            ff = config.intermediate_size
            ops.append(_op(seg, layer_id, 'mlp.gate', p['mlp.gate'], seq_len, ff, h))
            ops.append(_op(seg, layer_id, 'mlp.up', p['mlp.up'], seq_len, ff, h))
            ops.append(_op(seg, layer_id, 'mlp.down', p['mlp.down'], seq_len, h, ff))
        else:
            mff = config.moe_intermediate_size
            k_act = config.num_active_experts
            ops.append(_op(seg, layer_id, 'routed.gate', p['routed.gate'], seq_len, mff, h, repeat=k_act))
            ops.append(_op(seg, layer_id, 'routed.up', p['routed.up'], seq_len, mff, h, repeat=k_act))
            ops.append(_op(seg, layer_id, 'routed.down', p['routed.down'], seq_len, h, mff, repeat=k_act))
            if config.num_shared_experts > 0:
                sff = config.shared_intermediate_size * config.num_shared_experts
                ops.append(_op(seg, layer_id, 'shared.gate', p['shared.gate'], seq_len, sff, h))
                ops.append(_op(seg, layer_id, 'shared.up', p['shared.up'], seq_len, sff, h))
                ops.append(_op(seg, layer_id, 'shared.down', p['shared.down'], seq_len, h, sff))

    if config.vocab_size > 0:
        ops.append(_op('lm_head', config.num_layers, 'lm_head', p['lm_head'], 1, config.vocab_size, h))
    return ops


def _capped_causal_pairs(seq_len, cap):
    """Exact sum_{t=1..L} min(t, cap)."""
    if seq_len <= cap:
        return (seq_len * (seq_len + 1)) // 2
    return (cap * (cap + 1)) // 2 + (seq_len - cap) * cap


def template_prefill_work(seq_len, config: GemmTemplateConfig):
    """Evaluate a declarative GEMM template at batch=1 and context length `seq_len`.

    Supported formulas per operator entry:
      - `dense`:       2 * (seq_len * token_mult) * n * k * repeat * layers
      - `fixed_dense`: 2 * m * n * k * repeat * layers (independent of seq_len, e.g. LM head)
      - `causal_attn`: 2 * heads * head_dim * (L*(L+1)/2) * qk_pv_mult * layers
      - `swa_attn`:    2 * heads * head_dim * sum_{t=1..L} min(t, window) * qk_pv_mult * layers
      - `sparse_attn`: 2 * heads * head_dim * sum_{t=1..L} min(t, topk) * qk_pv_mult * layers
    """
    ops = []
    for idx, spec in enumerate(config.operators):
        formula = spec['formula']
        layers = int(spec.get('layers', 1))
        repeat = int(spec.get('repeat', 1))
        if formula == 'dense':
            token_mult = int(spec.get('token_mult', 1))
            m = seq_len * token_mult
            n, k = int(spec['n']), int(spec['k'])
            flops = 2 * m * n * k * repeat * layers
        elif formula == 'fixed_dense':
            m, n, k = int(spec.get('m', 1)), int(spec['n']), int(spec['k'])
            flops = 2 * m * n * k * repeat * layers
        elif formula == 'causal_attn':
            heads, hd = int(spec['heads']), int(spec['head_dim'])
            qk_pv = int(spec.get('qk_pv_mult', 2))
            compress = int(spec.get('compress_ratio', 1))
            eff_len = max(1, seq_len // compress)
            pairs = (eff_len * (eff_len + 1)) // 2
            m, n, k = eff_len, eff_len, hd
            flops = 2 * heads * hd * pairs * qk_pv * repeat * layers
        elif formula in ('swa_attn', 'sparse_attn'):
            heads, hd = int(spec['heads']), int(spec['head_dim'])
            cap = int(spec['window'] if formula == 'swa_attn' else spec['topk'])
            qk_pv = int(spec.get('qk_pv_mult', 2))
            pairs = _capped_causal_pairs(seq_len, cap)
            m, n, k = seq_len, cap, hd
            flops = 2 * heads * hd * pairs * qk_pv * repeat * layers
        else:
            raise ValueError(f'Unsupported formula {formula!r} for operator {spec["name"]}')

        ops.append({
            'phase': 'prefill',
            'segment': 'template',
            'layer_id': idx,
            'batch': 1,
            'kernel': spec['name'],
            'role': spec['role'],
            'precision': spec['precision'],
            'm': m,
            'n': n,
            'k': k,
            'repeat': repeat * layers,
            'flops': flops,
        })
    return ops
