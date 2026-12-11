"""先统计 Trace 的请求长度桶，再展开模型算子并计算各精度情景的平均 FLOP。"""

import csv
import json
from bisect import bisect_left
from collections import Counter

import numpy as np

from area_model.chip import positive_integer
from .generic_model import (
    STANDARD_ROLES,
    load_generic_config,
    load_template_config,
    prefill_work as generic_prefill_work,
    template_prefill_work,
)

# H/Q/E 对应前三项。FP32 单独记录，三精度硬件评估只取前三项。
PRECISIONS = ('BF16', 'FP8', 'FP4', 'FP32')
PRECISION_RANK = {'FP32': 4, 'BF16': 3, 'FP8': 2, 'FP4': 1}


def load_model(path):
    """返回模型配置和对应的算子生成函数。"""
    raw = json.loads(path.read_text())
    arch = raw.get('arch')
    if arch == 'transformer':
        return load_generic_config(path), generic_prefill_work
    if arch == 'gemm_template':
        return load_template_config(path), template_prefill_work
    raise ValueError(f"Unsupported model arch {arch!r} in {path}")


def read_trace_histogram(path, contexts):
    """将原始请求长度归入 (下界, 上界] 桶，返回总请求数和各桶权重。"""
    bin_counts = [0] * len(contexts)
    total_requests = 0
    with path.open(newline='') as stream:
        for row in csv.DictReader(stream):
            length = positive_integer(row['input_tokens'])
            count = positive_integer(row['requests'])
            if length > contexts[-1]:
                raise ValueError(f'Input length {length} exceeds max context {contexts[-1]}')
            # bisect_left 在升序上界列表中找第一个 >= length 的位置。
            bin_index = bisect_left(contexts, length)
            bin_counts[bin_index] += count
            total_requests += count
    if total_requests == 0:
        raise ValueError('Empty request histogram')

    context_weights = []
    lower_tokens = 0
    for upper_tokens, count in zip(contexts, bin_counts):
        context_weights.append({
            'upper_tokens': upper_tokens,
            'requests': count,
            'weight': count / total_requests,
            'lower_tokens_exclusive': lower_tokens,
        })
        lower_tokens = upper_tokens
    return total_requests, context_weights


def migration_maps(path, selected):
    """读取精度迁移 JSON，按角色展开情景继承，得到每个情景的完整映射。"""
    spec = json.loads(path.read_text())
    monotonic = bool(spec.get('monotonic', True))
    valid_roles = set(STANDARD_ROLES)

    resolved = {}
    for scenario in spec['scenarios']:
        name = scenario['id']
        parent = scenario.get('parent')
        # 复制父情景再改动，避免子情景的变更写回父情景。
        mapping = resolved[parent].copy() if parent is not None else {}
        for role, mode in scenario['changes'].items():
            if role not in valid_roles or mode not in PRECISIONS[:3]:
                raise ValueError(f'Invalid change {role}={mode} in {name}')
            mapping[role] = mode
        resolved[name] = mapping

    return {name: resolved[name] for name in selected}, monotonic


def _resolve_precision(native, target, monotonic):
    """根据情景目标和原生精度决定这一项计算量归到哪一档。"""
    if target is None or native == 'FP32':
        return native
    # 单调迁移只允许保持或降低精度。原生 FP4 碰到 FP8 目标仍按 FP4 计。
    if monotonic and PRECISION_RANK[native] < PRECISION_RANK[target]:
        return native
    return target


def mapped(counts, mapping, monotonic=True):
    """将以 (角色, 原生精度) 为键的 FLOP 表，合并成按目标精度排列的四个数。"""
    totals = dict.fromkeys(PRECISIONS, 0)
    for (role, native_precision), flops in counts.items():
        compute_precision = _resolve_precision(native_precision, mapping.get(role), monotonic)
        totals[compute_precision] += flops
    return [totals[mode] for mode in PRECISIONS]


def work_inputs(config, paths):
    """返回各精度情景下的三精度平均负载，以及长度权重和负载明细表。"""
    # 1. 读取模型配置和长度桶上界。
    contexts = [positive_integer(value) for value in config['contexts']]
    model, prefill_fn = load_model(paths['model'])

    # 2. 读取 Trace 长度分布和精度迁移情景。
    total_requests, context_weights = read_trace_histogram(paths['trace'], contexts)
    stages, monotonic = migration_maps(paths['migrations'], config['scenarios'])

    # 3. 对每个有请求的桶上界展开模型算子，按 (角色, 原生精度) 累加整份 Trace 的总 FLOP。
    trace_flops = Counter()
    for row in context_weights:
        request_count = row['requests']
        if request_count == 0:
            continue
        length = row['upper_tokens']
        for op in prefill_fn(length, config=model):
            trace_flops[op['role'], op['precision']] += op['flops'] * request_count

    # 4. 按每个情景的精度映射归类，并除以请求总数得到平均单请求 FLOP。
    scenario_work = []
    weighted_work = []
    for scenario, mapping in stages.items():
        bf16, fp8, fp4, fp32 = mapped(trace_flops, mapping, monotonic)
        bf16_mean = bf16 / total_requests
        fp8_mean = fp8 / total_requests
        fp4_mean = fp4 / total_requests
        scenario_work.append([bf16_mean, fp8_mean, fp4_mean])
        weighted_work.append({
            'scenario': scenario,
            'requests': total_requests,
            'H_mean_flops': bf16_mean,
            'Q_mean_flops': fp8_mean,
            'E_mean_flops': fp4_mean,
            'excluded_fp32_mean_flops': fp32 / total_requests,
        })

    # work 形状为 [情景数, 3]，三列依次对应 BF16、FP8、FP4。
    work = np.array(scenario_work)
    return work, {
        'context_weights': context_weights,
        'weighted_work': weighted_work,
    }
