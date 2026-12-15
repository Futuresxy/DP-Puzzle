"""逐个上下文展开 Prefill 算子，独立解析基于角色的精度方案。"""
import json

from .generic_model import (
    STANDARD_ROLES,
    load_block_config,
    load_legacy_block,
    load_template_config,
    template_prefill_work,
)

PRECISION_RANK = {'BF16': 3, 'FP16': 3, 'FP32': 4, 'TF32': 4, 'FP8': 2, 'FP4': 1}
PRECISIONS = tuple(PRECISION_RANK)


def load_model(path):
    """返回模型配置和对应的算子生成函数。"""
    raw = json.loads(path.read_text())
    arch = raw.get('arch')
    if arch == 'repeated_transformer_block':
        return load_block_config(raw), template_prefill_work
    if arch == 'transformer':
        return load_legacy_block(raw), template_prefill_work
    if arch == 'gemm_template':
        return load_template_config(path), template_prefill_work
    raise ValueError(f'Unsupported model arch {arch!r} in {path}')


def migration_maps(path, selected=None):
    """按文件顺序继承情景。缺省评估文件中所有方案。"""
    spec = json.loads(path.read_text())
    if spec.get('match_by', 'role') != 'role':
        raise ValueError('Precision policies require match_by=role')
    resolved = {}
    for scenario in spec['scenarios']:
        name = scenario['id']
        parent = scenario.get('parent')
        if not name or name in resolved or (parent is not None and parent not in resolved):
            raise ValueError(f'Invalid scenario {name!r} or parent {parent!r}')
        mapping = resolved[parent].copy() if parent is not None else {}
        for role, mode in scenario['changes'].items():
            if role not in STANDARD_ROLES or mode not in PRECISIONS:
                raise ValueError(f'Invalid change {role}={mode} in {name}')
            mapping[role] = mode
        resolved[name] = mapping
    if selected is not None:
        resolved = {name: resolved[name] for name in selected}
    if not resolved:
        raise ValueError('Expected at least one precision scenario')
    return resolved, spec.get('monotonic', True)


def _resolve_precision(native, target, monotonic):
    """保留原生标签，只有情景指定的角色才发生精度迁移。"""
    if native not in PRECISIONS:
        raise ValueError(f'Unsupported precision {native!r}')
    if target is None or (monotonic and PRECISION_RANK[native] < PRECISION_RANK[target]):
        return native
    return target
