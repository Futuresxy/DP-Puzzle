"""Run the two prefill experiments from a JSON config and standalone input snapshots."""
import argparse
import csv
import fcntl
import hashlib
import json
import os
import tempfile
from pathlib import Path

import numpy as np

from budgets import sweep
from chip import Chip, MODES, number, service_times
from workload import work_inputs

HERE = Path(__file__).resolve().parent
METHODS = ('upper_edge', 'observed')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, rows):
    with path.open('w',newline='') as stream:
        writer = csv.DictWriter(stream,rows[0].keys(),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def stage_weights(cfg):
    stages = cfg['scenarios']
    if 'scenario_weights' in cfg:
        mapping = cfg['scenario_weights']
        if not set(stages) <= mapping.keys():
            raise ValueError('Every selected scenario needs a weight')
        weights = np.array([float(mapping[s]) for s in stages])
        if not np.isfinite(weights).all() or (weights <= 0).any():
            raise ValueError('Selected scenario weights must be positive and finite')
        return weights / weights.sum()
    return np.full(len(stages),1/len(stages))


def fixed_case(chip, demand, weights, cfg):
    hw, physical, active = chip.hardware(number(cfg['alpha']), number(cfg['beta']))
    rates = active*chip.rate
    times = np.array([service_times(stage,rates) for stage in demand])
    times = np.vstack((times,weights @ times))
    if not np.isfinite(times[:,chip.base]).all():
        raise ValueError('Baseline cannot serve all selected stages at the fixed budget')
    scores = []
    for j,ratio in enumerate(chip.ratios):
        for i,stage in enumerate([*cfg['scenarios'],'All']):
            t = times[i,j]
            scores.append(dict(ratio=ratio,scenario=stage,mean_seconds=t,baseline_seconds=times[i,chip.base],
                               speedup=times[i,chip.base]/t,rank=int(1+(times[i]<t).sum()),
                               physical=physical[j],**{'active_'+m:int(k) for m,k in zip(MODES,active[j])}))
    return hw, scores


def upper_edge_times(chip, hw, cases, bins, scores, cfg):
    """Per-length seconds at the reference budget, before request weighting."""
    active = np.array([row['active'] for row in hw]).reshape(len(chip.ratios),len(MODES))
    rates = chip.rate * active
    by_length = {row['upper_tokens']: row for row in bins}
    rows = []
    for case in cases:
        context = case['context']
        frequency = by_length[context]
        work = [case[k+'_flops'] for k in ('H','Q','E')]
        times = service_times(work,rates)
        if not np.isfinite(times[chip.base]):
            raise ValueError(f'Baseline cannot serve scenario {case["scenario"]} at {context} tokens')
        for ratio,seconds in zip(chip.ratios,times):
            rows.append(dict(context=context,requests=frequency['requests'],weight=frequency['weight'],
                             scenario=case['scenario'],ratio=ratio,seconds=seconds,
                             baseline_seconds=times[chip.base],speedup=times[chip.base]/seconds))
    if cfg['fixed_lengths']=='upper_edge':
        expected = {(r['scenario'],r['ratio']):r['mean_seconds'] for r in scores}
        totals = {}
        for row in rows:
            if row['requests']:
                key = (row['scenario'],row['ratio'])
                totals[key] = totals.get(key,0.0) + row['weight']*row['seconds']
        for key,time in totals.items():
            np.testing.assert_allclose(time,expected[key],rtol=2e-13,atol=0)
    return rows


def write_summary(path, chip, hw, scores, cfg):
    """Write a human-readable Markdown summary of absolute throughput and scenario speedups."""
    by_ratio = {r: {} for r in chip.ratios}
    for row in hw:
        by_ratio[row['ratio']][row['mode']] = row
    area_budget = hw[0]['area_budget_mm2']
    power_budget = hw[0]['array_budget_w']
    lines = [
        '# DP-Puzzle DSE Summary Report',
        '',
        f"- **Baseline**: `{cfg['baseline']}` ({chip.n0} cores, {chip.d} DP/core)",
        f"- **Fixed Budget**: `alpha={cfg['alpha']}` (area budget `{area_budget:.2f} mm²`), `beta={cfg['beta']}` (array power budget `{power_budget:.2f} W`)",
        f"- **Scenarios**: {', '.join(cfg['scenarios'])} (length mode: `{cfg['fixed_lengths']}`)",
        '',
        '## 1. Effective Cores & Absolute Throughput (TFLOPS)',
        '',
        '| Ratio | Ext | Physical Cores | Active Cores (BF16/MXFP8/MXFP4) | BF16 (TFLOPS) | MXFP8 (TFLOPS) | MXFP4 (TFLOPS) |',
        '|---|---|---:|---:|---:|---:|---:|',
    ]
    for j, ratio in enumerate(chip.ratios):
        h, q, e = by_ratio[ratio]['BF16'], by_ratio[ratio]['MXFP8'], by_ratio[ratio]['MXFP4']
        lines.append(
            f"| `{ratio}` | {chip.ext_types[j]} | {h['physical']} | "
            f"{h['active']} / {q['active']} / {e['active']} | "
            f"{h['tflops']:.3f} | {q['tflops']:.3f} | {e['tflops']:.3f} |"
        )
    stages = [*cfg['scenarios'], 'All']
    only_stages = list(cfg['scenarios'])
    score_map = {(r['ratio'], r['scenario']): r for r in scores}
    best_per_stage = {
        s: max(score_map[(ratio, s)]['speedup'] for ratio in chip.ratios)
        for s in only_stages
    }
    metrics = {}
    for ratio in chip.ratios:
        sps = [score_map[(ratio, s)]['speedup'] for s in only_stages]
        geomean = float(np.exp(np.mean(np.log(sps))))
        regrets = {s: 1.0 - score_map[(ratio, s)]['speedup'] / best_per_stage[s] for s in only_stages}
        worst_stage = max(regrets, key=regrets.get)
        best_stage = max(only_stages, key=lambda s: score_map[(ratio, s)]['speedup'])
        metrics[ratio] = dict(
            geomean=geomean,
            max_regret=regrets[worst_stage],
            worst_stage=worst_stage,
            best_stage=best_stage,
            best_speedup=score_map[(ratio, best_stage)]['speedup'],
        )
    ordered = sorted((r for r in scores if r['scenario'] == 'All'), key=lambda r: r['rank'])
    lines.extend([
        '',
        '## 2. Speedup vs Baseline & Robustness (Ranked by `All`)',
        '',
        '| Rank | Ratio | Ext | ' + ' | '.join(stages) + ' | Geomean | Max Regret | Peak Scene |',
        '|---:|---|---|' + '|'.join(['---:'] * len(stages)) + '|---:|---:|---|',
    ])
    for r in ordered:
        ratio = r['ratio']
        ext = chip.ext_types[chip.ratios.index(ratio)]
        vals = ' | '.join(f"{score_map[(ratio, s)]['speedup']:.2f}×" for s in stages)
        m = metrics[ratio]
        lines.append(
            f"| {r['rank']} | `{ratio}` | {ext} | {vals} | "
            f"{m['geomean']:.2f}× | {m['max_regret']*100:.1f}% ({m['worst_stage']}) | "
            f"{m['best_stage']} ({m['best_speedup']:.2f}×) |"
        )
    robust_ratio = min(chip.ratios, key=lambda rt: metrics[rt]['max_regret'])
    rm = metrics[robust_ratio]
    peak_ratio = max(chip.ratios, key=lambda rt: metrics[rt]['best_speedup'])
    pm = metrics[peak_ratio]
    lines.extend([
        '',
        '## 3. Architecture Decision Insights',
        '',
        f"- **Most Balanced / Robust Choice (Minimax Regret)**: `{robust_ratio}` — "
        f"max regret **{rm['max_regret']*100:.1f}%** (worst in `{rm['worst_stage']}`), "
        f"Geomean **{rm['geomean']:.2f}×**, time-weighted `All` **{score_map[(robust_ratio, 'All')]['speedup']:.2f}×**.",
        f"- **Highest Specialist Peak (Betting on Target Scenario)**: `{peak_ratio}` — "
        f"achieves **{pm['best_speedup']:.2f}×** in `{pm['best_stage']}` "
        f"(with max regret **{pm['max_regret']*100:.1f}%** in `{pm['worst_stage']}`).",
    ])
    path.write_text('\n'.join(lines) + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,default=HERE/'study.json')
    parser.add_argument('--hardware',type=Path,help='Override the hardware CSV (relative to current directory)')
    parser.add_argument('--scenarios',nargs='+',help='Score these scenario IDs in the given order')
    parser.add_argument('--sweep-lengths',choices=METHODS)
    parser.add_argument('--fixed-lengths',choices=METHODS)
    parser.add_argument('--output',type=Path,default=HERE/'results')
    parser.add_argument('--no-plots',action='store_true',help='Compute tables without a TeX installation')
    args = parser.parse_args()
    cfg = json.loads(args.config.read_text())
    for field in ('scenarios','sweep_lengths','fixed_lengths'):
        value = getattr(args,field)
        if value is not None:
            cfg[field] = value
    methods = list(dict.fromkeys([cfg['fixed_lengths'],cfg['sweep_lengths']]))
    if any(m not in METHODS for m in methods):
        parser.error('Length method must be observed or upper_edge')
    paths = {k:(args.config.parent/cfg[k]).resolve() for k in ('hardware','model','migrations','trace')}
    if 'operator_ledger' in cfg:
        paths['operator_ledger'] = (args.config.parent / cfg['operator_ledger']).resolve()
    if args.hardware:
        paths['hardware'] = args.hardware.resolve()
    out = args.output.resolve()
    chip = Chip(paths['hardware'],cfg)
    workloads, tables = work_inputs(cfg,paths,methods)
    weights = stage_weights(cfg)
    hw,scores = fixed_case(chip,workloads[cfg['fixed_lengths']],weights,cfg)
    tables['upper_edge_times'] = upper_edge_times(chip,hw,tables['cases'],tables['context_weights'],scores,cfg)
    tables.update(hardware=hw,fixed_scores=scores)
    if cfg['sweep_lengths'] == cfg['fixed_lengths']:
        tables['sweep_reference_scores'] = scores
    else:
        _, tables['sweep_reference_scores'] = fixed_case(chip,workloads[cfg['sweep_lengths']],weights,cfg)
    tables.update(sweep(chip,weights @ workloads[cfg['sweep_lengths']],cfg))
    summary = sorted((r for r in scores if r['scenario']=='All'),key=lambda r:r['rank'])
    # Publish complete results only after calculations and requested figures succeed.
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.dse-',dir=out.parent) as temp:
        tmp = Path(temp)
        for name,rows in tables.items():
            save(tmp/(name+'.csv'),rows)
        write_summary(tmp/'summary.md', chip, hw, scores, cfg)
        if not args.no_plots:
            from plot import render
            render(tmp,number(cfg['alpha']),tmp/'out')
        manifest = dict(format='dp-puzzle-dse-v1',status='analytical_uncalibrated',config=cfg,
                        scenario_weights=dict(zip(cfg['scenarios'],weights)),
                        input_files={k:dict(name=p.name,sha256=digest(p)) for k,p in paths.items()},
                        code_sha256={p.name:digest(p) for p in sorted(HERE.glob('*.py'))},
                        outputs={p.relative_to(tmp).as_posix():digest(p)
                                 for p in sorted(tmp.rglob('*')) if p.is_file()})
        marker = tmp/'manifest.json'
        marker.write_text(json.dumps(manifest,indent=2)+'\n')
        out.mkdir(exist_ok=True)
        lock = os.open(out,os.O_RDONLY)
        try:
            fcntl.flock(lock,fcntl.LOCK_EX)
            prior = out/'manifest.json'
            old_outputs = {}
            if any(out.iterdir()):
                if not prior.is_file():
                    raise ValueError(f'Use an empty or previous DSE result directory: {out}')
                old = json.loads(prior.read_text())
                if old.get('format') != 'dp-puzzle-dse-v1':
                    raise ValueError(f'Unrecognized result manifest in {out}')
                old_outputs = old['outputs']
            protected = {*paths.values(),args.config.resolve()}
            if any((out/name).resolve() in protected for name in manifest['outputs']):
                raise ValueError('An output file would overwrite an input')
            for name in manifest['outputs']:
                destination = out/name
                destination.parent.mkdir(parents=True, exist_ok=True)
                (tmp/name).replace(destination)
            for name in ('five_scenarios_compare.pdf','budget_sweep.pdf'):
                for relative in (name, f'out/{name}'):
                    if relative in old_outputs and relative not in manifest['outputs']:
                        (out/relative).unlink(missing_ok=True)
            marker.replace(prior)
        finally:
            os.close(lock)
    print(f"Fixed ({cfg['fixed_lengths']}), {','.join(cfg['scenarios'])}, best overall:")
    for r in summary:
        print(f"{r['ratio']:>8}  {r['mean_seconds']:.6f} s  {r['speedup']:.6f}x")
    print(f"Sweep ({cfg['sweep_lengths']}): {out/'reference_bands.csv'}")


if __name__ == '__main__':
    main()
