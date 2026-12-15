"""对每个模型、Prefill 长度、精度方案评估硬件表中的全部配比。"""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from area_model.chip import Chip, number
from compute_model.generic_model import context_mode
from compute_model.workload import PRECISIONS, load_model, migration_maps
from dse.evaluate import MODE_PROXY, ROLE_LABELS, eta_k, evaluate_model, format_ctx, hardware_table, minimax

DEFAULT_OUTPUT = ROOT / 'results/operator_dse'


def parse_length(value):
    token = str(value)
    if not re.fullmatch(r'[1-9][0-9]*[kK]?', token):
        raise ValueError(f'Expected positive token count or Ki-token length, got {value!r}')
    return int(token[:-1]) * 1024 if token[-1].lower() == 'k' else int(token)


def fingerprint(path):
    path = path.resolve()
    label = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path.name
    return dict(path=str(label), sha256=sha256(path.read_bytes()).hexdigest())


def save_csv(path, rows):
    with path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys(), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def workload_report(meta, mixes):
    modes = [p for p in PRECISIONS if any(r[p + '_flops'] for r in mixes)]
    lines = [
        '# Prefill GEMM 负载报告', '',
        '单请求有效 FLOPs，排除 LM Head 和 K 补零。1 MAC 计 2 FLOPs。注意力核心包含 QK 和 PV。', '',
        '| 模型 | 长度 | 上下文 | 总量 (TFLOP) | ' + ' | '.join(ROLE_LABELS.values()) + ' |',
        '|---|---:|---|---:|' + '---:|' * len(ROLE_LABELS),
    ]
    for r in mixes:
        if r['recipe'] == meta['recipes'][0]:
            shares = [f"{r['role_' + role + '_flops'] / r['flops']:.3%}" for role in ROLE_LABELS]
            lines.append(f"| {r['model']} | {r['context']} | {r['context_mode']} | {r['flops'] / 1e12:,.3f} | "
                         + ' | '.join(shares) + ' |')
    lines += ['', '## 各精度的计算量 (TFLOP) 与占比', '', '[原始数据](precision_mix.csv)', '',
              '| 模型 | 长度 | 方案 | ' + ' | '.join(modes) + ' |', '|---|---:|---|' + '---:|' * len(modes)]
    for r in mixes:
        cells = [f"{r[p + '_flops'] / 1e12:,.3f} ({r[p + '_pct']:.3f}%)" if r[p + '_flops'] else '—'
                 for p in modes]
        lines.append(f"| {r['model']} | {r['context']} | {r['recipe']} | " + ' | '.join(cells) + ' |')
    return '\n'.join(lines) + '\n'


def hardware_report(meta, hardware):
    """按精度列出各配比的面积、激活功耗与吞吐。"""
    lines = [
        '# 硬件面积与功耗预算', '',
        f"本批次用于 {'、'.join(m['name'] for m in meta['models'])}，长度 {' / '.join(meta['contexts'])}，"
        f"方案 {' / '.join(meta['recipes'])}。硬件供给由硬件表和预算决定，各负载共用。", '',
        f"基线 `{meta['baseline']}`，{meta['baseline_cores']} 核，每核 {meta['dp_per_core']} 个 DP。"
        f"α = {meta['alpha']}，β = {meta['beta']}。面积预算 {hardware[0]['area_budget_mm2']:.2f} mm²，"
        f"功耗预算 {hardware[0]['core_power_budget_w']:.2f} W。", '',
        '同一物理核心在不同精度间复用。面积决定物理核数，功耗进一步限制激活核数。'
        '倍数按同精度基线归一化，未计算子 K 补齐。', '',
        '| 配比 | 模式 | 原生 K | 物理核 | 激活核 | 面积 mm² | 核功耗合计 W | 仅面积约束 | 联合约束 | TFLOP/s |',
        '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for h in hardware:
        lines.append(f"| {h['ratio']} | {h['mode']} | {h['k_native']} | {h['physical']} | {h['active']} | "
                     f"{h['area_used_mm2']:.2f} | {h['core_power_w']:.2f} | {h['area_only_gain']:.3f}× | "
                     f"{h['budget_gain']:.3f}× | {h['tflops']:.2f} |")
    lines += ['', f"硬件表 `{meta['hardware']['path']}`。状态为 `{meta['status']}`。"
              '原始数据和来源见 [硬件表](hardware_effective.csv) 与 [配置记录](run_meta.json)。']
    return '\n'.join(lines) + '\n'


def summary(meta, scores, ranking):
    best = ranking[0]['max_loss']
    selected = '、'.join(r['ratio'] for r in ranking if r['max_loss'] == best)
    lines = [
        '# Prefill GEMM 配比评估', '',
        '[硬件预算报告](hardware.md) · [算子与精度负载报告](workload.md) · [有效 FLOPs 数据](precision_mix.csv)', '',
        f"**{selected}** 在 {len(scores) // len(ranking)} 个场景中的最大相对吞吐损失最低，为 **{best:.2%}**。", '',
        f"基线 `{meta['baseline']}`，{meta['baseline_cores']} 核，每核 {meta['dp_per_core']} 个 DP，"
        f"α = {meta['alpha']}，β = {meta['beta']}。所有配比共享面积、功耗预算。", '',
        '每个场景的损失为 1 − 最短服务时间 / 当前服务时间。下表列出各配比的最大损失和一个对应场景。', '',
        '| 配比 | 最大损失 | 模型 | 上下文 | 方案 |', '|---|---:|---|---:|---|',
    ]
    for r in ranking:
        lines.append(f"| {r['ratio']} | {r['max_loss']:.2%} | {r['model']} | {r['context']} | {r['recipe']} |")
    lines += ['', '## 相对同一场景基线的吞吐倍数', '',
              '每格依次给出 K 补齐后、无补齐时的倍数。两者分别使用对应口径的基线。', '',
              ' · '.join(f"{s['id']} {s.get('label', '')}" for s in meta['scenarios']), '']
    lookup = {(s['model'], s['seq_len'], s['recipe'], s['ratio']): s for s in scores}
    for model in meta['models']:
        for length, mode in zip(meta['lengths'], model['context_modes']):
            lines += [f"### {model['name']} · {format_ctx(length)} · {mode}", '',
                      '| 配比 | ' + ' | '.join(meta['recipes']) + ' |',
                      '|---|' + '---:|' * len(meta['recipes'])]
            for ratio in meta['ratios']:
                rows = [lookup[model['name'], length, q, ratio] for q in meta['recipes']]
                cells = [f"{r['speedup_padded']:.3f} ({r['speedup_ideal']:.3f})" for r in rows]
                lines.append(f"| {ratio} | " + ' | '.join(cells) + ' |')
            lines.append('')
    lines += ['`analytical_uncalibrated` · 单请求纯计算估算，排除 LM Head。因果 PV 的代表 K 取序列长度。',
              '未计 M/N 边界、专家不均衡、访存、通信、非 GEMM、转换和流水开销。精度方案未验证模型质量。']
    return '\n'.join(lines) + '\n'


def run(args):
    cfg = json.loads(args.config.read_text())
    base = args.config.parent
    paths = args.models or [base / p for p in cfg['models']]
    hardware_path = args.hardware or base / cfg['hardware']
    recipes_path = args.recipes or base / cfg['recipes']
    lengths = [parse_length(v) for v in (args.lengths or cfg['lengths'])]
    if not paths or not lengths or len(set(lengths)) != len(lengths):
        raise ValueError('Expected models and distinct context lengths')
    alpha, beta = args.alpha or cfg['alpha'], args.beta or cfg['beta']
    policies, monotonic = migration_maps(recipes_path, args.scenarios or cfg.get('scenarios'))
    chip = Chip(hardware_path, cfg)
    hardware = hardware_table(chip, number(alpha), number(beta))
    scores, mixes, costs, models = [], [], [], []
    for path in paths:
        model, generate = load_model(path)
        slug = re.sub(r'[^\w]+', '_', model.name.lower()).strip('_')
        if not slug or any(m['slug'] == slug for m in models):
            raise ValueError(f'Expected a unique model name, got {model.name!r}')
        models.append(dict(name=model.name, slug=slug, source=fingerprint(path),
                           max_context=model.max_context,
                           native_context=model.native_context or model.max_context,
                           context_modes=[context_mode(n, model) for n in lengths]))
        rows, demand, details = evaluate_model(model, generate, lengths, policies, monotonic,
                                               hardware, cfg['baseline'])
        scores.extend(rows)
        mixes.extend(demand)
        costs.extend(details)

    ranking = minimax(scores)
    labels = {s['id']: s for s in json.loads(recipes_path.read_text())['scenarios']}
    meta = dict(status='analytical_uncalibrated', scope='prefill_gemm', lm_head=False,
                config=fingerprint(args.config), hardware=fingerprint(hardware_path),
                precision_policy=fingerprint(recipes_path), baseline=cfg['baseline'],
                baseline_cores=chip.n0, dp_per_core=chip.d, alpha=alpha, beta=beta,
                ratios=chip.ratios, lengths=lengths, contexts=list(map(format_ctx, lengths)),
                recipes=list(policies), scenarios=[labels[q] for q in policies],
                monotonic=monotonic, resolved_policies=policies, mode_proxy=MODE_PROXY, models=models)
    if not args.hardware and 'hardware_source' in cfg:
        meta['hardware_source'] = cfg['hardware_source']
    out = args.output
    out.mkdir(parents=True, exist_ok=True)
    (out / 'run_meta.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2) + '\n')
    for name, rows in [('hardware_effective', hardware), ('operator_scores', scores),
                       ('operator_costs', costs), ('precision_mix', mixes), ('minimax', ranking)]:
        save_csv(out / f'{name}.csv', rows)
    (out / 'workload.md').write_text(workload_report(meta, mixes))
    (out / 'hardware.md').write_text(hardware_report(meta, hardware))
    (out / 'summary.md').write_text(summary(meta, scores, ranking))
    print(f"{len(mixes)} cases × {len(ranking)} ratios. Minimax {ranking[0]['ratio']} "
          f"({ranking[0]['max_loss']:.2%}). Results in {out}")
    if args.plot:
        from dse.plot_operator_dse import plot
        plot(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=ROOT / 'configs/operator_dse.json')
    parser.add_argument('--hardware', type=Path)
    parser.add_argument('--recipes', type=Path)
    parser.add_argument('--models', nargs='+', type=Path)
    parser.add_argument('--lengths', nargs='+', help='上下文 token 数，例如 4097 32K 128K')
    parser.add_argument('--scenarios', nargs='+', help='精度方案 ID，缺省使用文件中所有方案')
    parser.add_argument('--alpha')
    parser.add_argument('--beta')
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument('--plot', action='store_true', help='同时生成 PNG 和矢量 PDF')
    args = parser.parse_args(argv)
    try:
        run(args)
    except (ValueError, KeyError, FileNotFoundError, ZeroDivisionError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
