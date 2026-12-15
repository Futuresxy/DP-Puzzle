"""在相同面积、功耗预算下计算单次 Prefill 的纯计算服务时间。"""
from math import isfinite

from compute_model.generic_model import context_mode
from compute_model.workload import PRECISIONS, _resolve_precision

# (活动功耗与算力的参考模式, 原生 K 和吞吐的除数)
MODE_PROXY = {
    'BF16': ('BF16', 1), 'FP16': ('BF16', 1),
    'FP32': ('BF16', 2), 'TF32': ('BF16', 2),
    'FP8': ('MXFP8', 1), 'FP4': ('MXFP4', 1),
}

# 同构 FFN、激活专家和共享专家都计入 FFN。每个算子在映射硬件前只计一次。
ROLE_LABELS = {'ffn': 'FFN', 'attn_proj': 'Q/K/V/O 投影', 'attn_core': '注意力核心', 'head_ctrl': '路由及控制'}


def padded_k(k_gemm, k_native):
    if k_gemm <= 0 or k_native <= 0:
        raise ValueError('K dimensions must be positive')
    return ((k_gemm + k_native - 1) // k_native) * k_native


def eta_k(k_gemm, k_native):
    return k_gemm / padded_k(k_gemm, k_native)


def format_ctx(length):
    return f'{length // 1024}K' if length % 1024 == 0 else str(length)


def hardware_table(chip, alpha, beta):
    """按精度保留从单 DP 到激活核数的完整预算计算。"""
    if not 0 < alpha <= 1 or not 0 < beta <= 1:
        raise ValueError('alpha and beta must be in (0, 1]')
    rows, _, _ = chip.hardware(alpha, beta=beta)
    base = {r['mode']: r['tflops'] for r in rows if r['ratio'] == chip.ratios[chip.base]}
    if any(not isfinite(r['tflops']) or r['tflops'] <= 0 for r in rows):
        raise ValueError('All hardware modes require positive throughput within budget')
    for row in rows:
        area_only = row['tflops'] * row['physical'] / row['active']
        row.update(area_only_tflops=area_only, area_only_gain=area_only / base[row['mode']],
                   budget_gain=row['tflops'] / base[row['mode']])
    return rows


def operator_cost(op, mode, hardware):
    """hardware 按功耗参考模式索引。FP32 与 TF32 复用 BF16 激活核数。"""
    proxy, divisor = MODE_PROXY[mode]
    hw = hardware[proxy]
    native, remainder = divmod(hw['k_native'], divisor)
    if remainder:
        raise ValueError(f'{proxy} K must be divisible by {divisor} for {mode}')
    rate = hw['tflops'] / divisor
    k = op['k']
    padded = padded_k(k, native)
    eta = k / padded
    ideal_ms = op['flops'] / (rate * 1e9)
    return dict(kernel=op['kernel'], role=op['role'], template_index=op['template_index'],
                heads=op.get('heads'), pairs_per_head=op.get('pairs_per_head'),
                native_precision=op['precision'], mode=mode, power_mode=proxy,
                active=hw['active'], budget_tflops=rate, m=op['m'], n=op['n'], k=k,
                repeat=op['repeat'], flops=op['flops'], k_native=native,
                k_padded=padded, eta_k=eta,
                ideal_ms=ideal_ms, padded_ms=ideal_ms / eta)


def evaluate_model(model, generate, lengths, policies, monotonic, hardware, baseline):
    """每个场景共享一份算子形状，按配比分别补齐 K 后串行累加时间。"""
    by_ratio = {}
    for row in hardware:
        by_ratio.setdefault(row['ratio'], {})[row['mode']] = row
    scores, mixes, details = [], [], []
    for length in lengths:
        ops = generate(length, model)
        roles = dict.fromkeys(ROLE_LABELS, 0)
        for op in ops:
            role = 'ffn' if op['role'].startswith('ffn') else op['role']
            roles[role] += op['flops']
        flops = sum(roles.values())
        if flops <= 0:
            raise ValueError(f'Expected positive Prefill FLOPs for {model.name}')
        shape = dict(model=model.name, seq_len=length, context=format_ctx(length),
                     context_mode=context_mode(length, model))
        role_flops = {'role_' + role + '_flops': f for role, f in roles.items()}
        for recipe, mapping in policies.items():
            case = dict(shape, recipe=recipe)
            work = [(op, _resolve_precision(op['precision'], mapping.get(op['role']), monotonic))
                    for op in ops]
            demand = dict.fromkeys(PRECISIONS, 0)
            for op, mode in work:
                demand[mode] += op['flops']
            mixes.append(dict(**case, flops=flops,
                              **{p + '_flops': f for p, f in demand.items()},
                              **{p + '_pct': 100 * f / flops for p, f in demand.items()}, **role_flops))

            current = {}
            for ratio, modes in by_ratio.items():
                costs = [operator_cost(op, mode, modes) for op, mode in work]
                ideal = sum(o['ideal_ms'] for o in costs)
                padded = sum(o['padded_ms'] for o in costs)
                for op in costs:
                    details.append(dict(**case, ratio=ratio, **op, time_pct=100 * op['padded_ms'] / padded))
                current[ratio] = dict(**case, ratio=ratio, flops=flops,
                                      time_ideal_ms=ideal, time_padded_ms=padded,
                                      workload_tflops=flops / (padded * 1e9), avg_eta_k=ideal / padded)

            best = min(row['time_padded_ms'] for row in current.values())
            for row in current.values():
                row.update(speedup_ideal=current[baseline]['time_ideal_ms'] / row['time_ideal_ms'],
                           speedup_padded=current[baseline]['time_padded_ms'] / row['time_padded_ms'],
                           throughput_loss=1 - best / row['time_padded_ms'])
                scores.append(row)
    return scores, mixes, details


def minimax(scores):
    """所有模型、长度、方案共用同一配比。损失按各场景自身最快吞吐归一化。"""
    worst = {}
    for row in scores:
        ratio = row['ratio']
        if ratio not in worst or row['throughput_loss'] > worst[ratio]['throughput_loss']:
            worst[ratio] = row
    result = [dict(ratio=r, max_loss=s['throughput_loss'], model=s['model'],
                   context=s['context'], recipe=s['recipe']) for r, s in worst.items()]
    return sorted(result, key=lambda r: r['max_loss'])
