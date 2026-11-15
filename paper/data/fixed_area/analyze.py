#!/usr/bin/env python3
"""Recompute nine-ratio core deployment; no workload search or plotting."""

import argparse
import csv
from fractions import Fraction as F
import hashlib
import io
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
PAPER = HERE.parents[1]
SOURCE = PAPER / 'data/DP_area_power/dp_latest_area_power_20261112.csv'
REFERENCE = PAPER / 'data/inputs/experiment.json'
ORDER = ('1:2:4', '1:2:6', '1:2:8', '1:2:12', '1:2:16',
         '1:4:4', '1:4:8', '1:6:12', '1:8:16')
BEGIN = '% BEGIN FIXED AREA ROWS'
END = '% END FIXED AREA ROWS'


def calculate():
    config = json.loads(REFERENCE.read_text())
    d = config['array_m'] * config['array_n']
    n0 = config['baseline_cores']
    alpha = F(str(config['tensor_area_fraction']))
    assert config['peripheral_growth'] == 0
    groups = {}
    for row in csv.DictReader(io.StringIO(SOURCE.read_text())):
        if int(row['h_native']) == 16:
            ratio = f"1:{int(row['q_native']) // 16}:{int(row['e_native']) // 16}"
            groups.setdefault(ratio, []).append(row)
    assert set(groups) == set(ORDER)
    for rows in groups.values():
        assert {r['format'] for r in rows} == {'bf16', 'mxfp8_e4m3', 'mxfp4_e2m1'}
        assert len(rows) == 3
        for key in ('area_um2', 'frequency_hz', 'initiation_interval_cycles',
                    'h_native', 'q_native', 'e_native'):
            assert len({r[key] for r in rows}) == 1, key
        assert all(r['status'] == 'PASS' for r in rows)
        assert all(F(r['frequency_hz']) == 10**9 for r in rows)
        assert all(int(r['initiation_interval_cycles']) == 1 for r in rows)
    a0 = F(groups['1:2:4'][0]['area_um2']) / 10**6
    core0 = d * a0 / alpha
    other = core0 - d * a0
    budget = n0 * core0
    result = []
    for ratio in ORDER:
        source = groups[ratio][0]
        area = F(source['area_um2']) / 10**6
        core = other + d * area
        count = budget // core
        assert count * core <= budget < (count + 1) * core
        record = dict(ratio=ratio, capacity=source['capacity'],
                      dp_area_um2=source['area_um2'],
                      core_area_mm2=float(core), cores=count,
                      remaining_area_mm2=float(budget - count * core))
        for p in 'hqe':
            k = int(source[f'{p}_native'])
            peak = F(2 * d * count * k, 1000)  # 1 GHz to TFLOP/s
            base_k = int(groups['1:2:4'][0][f'{p}_native'])
            record[f'{p}_tflops'] = float(peak)
            record[f'{p}_vs_baseline'] = float(F(count * k, n0 * base_k))
        result.append(record)
    assert result[0]['cores'] == n0
    metadata = dict(
        scope='Analytical core-pool area budget and exclusive-mode peak throughput',
        source_sha256=hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        reference_config_sha256=hashlib.sha256(REFERENCE.read_bytes()).hexdigest(),
        dp_per_core=d, baseline_cores=n0, baseline_dp_area_fraction=float(alpha),
        frequency_hz=10**9, initiation_interval=1,
        fixed_other_area_per_core_mm2=float(other), area_budget_mm2=float(budget),
        assumptions=['Fixed array organization and non-DP area per core',
                     'Subtract fixed chip-level area before allocating the core pool',
                     'Sufficient supply; each precision uses the shared datapaths exclusively'],
        designs=result,
    )
    # Pareto dominance maximizes each selected precision peak. These are
    # fixed-area throughput objectives, without a chip power constraint.
    metadata['pareto'] = {}
    for name, objectives in [('HQE', 'hqe'), ('QE', 'qe')]:
        dominators = {
            b['ratio']: [a['ratio'] for a in result
                         if all(a[p + '_tflops'] >= b[p + '_tflops'] for p in objectives)
                         and any(a[p + '_tflops'] > b[p + '_tflops'] for p in objectives)]
            for b in result
        }
        metadata['pareto'][name] = dict(
            maximize=[p + '_tflops' for p in objectives],
            frontier=[ratio for ratio, others in dominators.items() if not others],
            dominated_by=dominators,
        )
    return metadata


def table_rows(rows):
    return '\n'.join(
        f"${r['ratio']}$ & {r['core_area_mm2']:.3f} & {r['cores']} & "
        f"{r['h_tflops']:.1f} & {r['q_tflops']:.1f} & {r['e_tflops']:.1f} " + r'\\'
        for r in rows
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Verify saved data and both inline tables')
    args = parser.parse_args()
    metadata = calculate()
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=list(metadata['designs'][0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(metadata['designs'])
    outputs = {'deployment.csv': stream.getvalue(),
               'deployment.json': json.dumps(metadata, indent=2) + '\n'}
    table = table_rows(metadata['designs'])
    if args.check:
        for name, expected in outputs.items():
            assert (HERE / name).read_text() == expected, name
        for name in ('main.tex', 'dp_puzzle.tex'):
            text = (PAPER / name).read_text()
            assert text.count(BEGIN) == text.count(END) == 1, name
            assert text.split(BEGIN)[1].split(END)[0].strip() == table, name
        print('PASS: nine deployments, integer-area bounds, saved data, and both inline tables.')
    else:
        for name, content in outputs.items():
            (HERE / name).write_text(content)
        print(table)


if __name__ == '__main__':
    main()
