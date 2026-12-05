"""Generic Dense / GQA / MoE Transformer prefill operator FLOPs generator."""
from dataclasses import dataclass, field
import json


DEFAULT_PRECISIONS = {
    'q_proj': 'FP8',
    'k_proj': 'FP8',
    'v_proj': 'FP8',
    'o_proj': 'FP8',
    'attn.qk': 'BF16',
    'attn.pv': 'BF16',
    'mlp.gate': 'FP8',
    'mlp.up': 'FP8',
    'mlp.down': 'FP8',
    'routed.gate': 'FP8',
    'routed.up': 'FP8',
    'routed.down': 'FP8',
    'shared.gate': 'FP8',
    'shared.up': 'FP8',
    'shared.down': 'FP8',
    'lm_head': 'BF16',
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


def _op(segment, layer_id, kernel, precision, m, n, k, repeat=1):
    flops = 2 * m * n * k * repeat
    return {
        'phase': 'prefill',
        'segment': segment,
        'layer_id': layer_id,
        'batch': 1,
        'kernel': kernel,
        'precision': precision,
        'm': m,
        'n': n,
        'k': k,
        'repeat': repeat,
        'flops': flops,
    }


def prefill_work(seq_len, config: TransformerConfig):
    """Generate per-layer prefill GEMM & Attention operators for a batch=1 request."""
    ops = []
    h = config.hidden_size
    nh = config.num_attention_heads
    nkv = config.num_kv_heads
    hd = config.head_dim
    p = config.precisions
    # Causal attention visible pairs: L*(L+1)/2; full attention: L*L
    attn_pairs = (seq_len * (seq_len + 1)) // 2 if config.causal else seq_len * seq_len

    for layer_id in range(config.num_layers):
        seg = 'transformer'
        ops.append(_op(seg, layer_id, 'q_proj', p['q_proj'], seq_len, nh * hd, h))
        ops.append(_op(seg, layer_id, 'k_proj', p['k_proj'], seq_len, nkv * hd, h))
        ops.append(_op(seg, layer_id, 'v_proj', p['v_proj'], seq_len, nkv * hd, h))
        ops.append({
            'phase': 'prefill', 'segment': seg, 'layer_id': layer_id, 'batch': 1,
            'kernel': 'attn.qk', 'precision': p['attn.qk'],
            'm': seq_len, 'n': seq_len, 'k': hd, 'repeat': nh,
            'flops': 2 * nh * attn_pairs * hd,
        })
        ops.append({
            'phase': 'prefill', 'segment': seg, 'layer_id': layer_id, 'batch': 1,
            'kernel': 'attn.pv', 'precision': p['attn.pv'],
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
