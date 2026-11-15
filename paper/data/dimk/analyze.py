#!/usr/bin/env python3
"""Derive native-K scaling metrics from the frozen single-DP measurements."""
import csv
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

DIRECTORY = Path(__file__).resolve().parent
FORMATS = {'bf16': 1, 'mxfp8_e4m3': 2, 'mxfp4_e2m1': 4}


def read_raw(source):
    path = DIRECTORY / source['local_copy']
    if sha256(path.read_bytes()).hexdigest() != source['sha256']:
        raise ValueError(f'Frozen source changed: {path.name}')
    with path.open(newline='') as stream:
        return list(csv.DictReader(stream))


def write_rows(name, rows):
    with (DIRECTORY / name).open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator='\n')
        writer.writeheader()
        for row in rows:
            writer.writerow({key: f'{value:.9f}' if isinstance(value, Decimal) else value
                             for key, value in row.items()})


def main():
    inputs = json.loads((DIRECTORY / 'sources.json').read_text())
    conditions = inputs['experiment']
    scales = conditions['dim_k']
    baseline = conditions['baseline_dim_k']
    rate_ghz = Decimal(str(conditions['frequency_hz'])) / Decimal(10**9)
    ii = conditions['ii_cycles']
    ops_per_mac = conditions['ops_per_mac']

    raw_area = read_raw(inputs['files']['area_csv'])
    raw_power = read_raw(inputs['files']['power_csv'])
    areas = {int(row['k_fp16']): row for row in raw_area}
    powers = {(int(row['k_fp16']), row['format']): row for row in raw_power}
    if len(raw_area) != len(scales) or set(areas) != set(scales):
        raise ValueError('Expected one DC result per dimension')
    if len(raw_power) != len(scales) * len(FORMATS) or set(powers) != {
        (k, fmt) for k in scales for fmt in FORMATS
    }:
        raise ValueError('Expected one power result per dimension and format')

    metrics = {}
    for k in scales:
        area = areas[k]
        for fmt, factor in FORMATS.items():
            point = powers[k, fmt]
            logical_k = int(point['logical_k'])
            if (logical_k != factor * k or Decimal(point['area_um2']) != Decimal(area['area_um2'])
                    or Path(point['dc_run']).name != area['run_id']
                    or point['export_id'] != area['export_id'] or point['design'] != area['capacity']):
                raise ValueError(f'Inconsistent source binding: dimK {k}, {fmt}')
            if point['status'] not in ('measured', 'retained_measured_baseline'):
                raise ValueError(f'Unmeasured power result: dimK {k}, {fmt}')
            throughput = Decimal(logical_k) * rate_ghz / ii
            energy_per_mac = Decimal(point['total_mw']) / throughput
            density = throughput * ops_per_mac * 1000 / Decimal(area['area_um2'])
            for name, expected in [('pj_per_mac', energy_per_mac), ('peak_tflops_per_mm2', density)]:
                if abs(Decimal(point[name]) - expected) > Decimal('1e-12'):
                    raise ValueError(f'Source metric mismatch: dimK {k}, {fmt}, {name}')
            metrics[k, fmt] = dict(
                dim_k=k, design=area['capacity'], format=fmt, mac_per_cycle=Decimal(logical_k) / ii,
                area_um2=area['area_um2'], total_power_mw=point['total_mw'],
                peak_gflops=throughput * ops_per_mac, peak_tflops_per_mm2=density,
                energy_pj_per_mac=energy_per_mac, peak_tops_per_w=ops_per_mac / energy_per_mac,
            )

    normalized = []
    for key, row in metrics.items():
        reference = metrics[baseline, key[1]]
        normalized.append(dict(row, relative_area=Decimal(row['area_um2']) / Decimal(reference['area_um2']),
                               relative_power=Decimal(row['total_power_mw']) / Decimal(reference['total_power_mw']),
                               relative_peak_area_efficiency=row['peak_tflops_per_mm2'] / reference['peak_tflops_per_mm2'],
                               relative_energy_per_mac=row['energy_pj_per_mac'] / reference['energy_pj_per_mac']))

    steps = []
    for smaller, larger in zip(scales, scales[1:]):
        for fmt in FORMATS:
            prev, curr = metrics[smaller, fmt], metrics[larger, fmt]
            area_ratio = Decimal(curr['area_um2']) / Decimal(prev['area_um2'])
            throughput_ratio = curr['peak_gflops'] / prev['peak_gflops']
            steps.append(dict(
                from_dim_k=smaller, to_dim_k=larger, format=fmt,
                area_ratio=area_ratio, peak_throughput_ratio=throughput_ratio,
                total_power_ratio=Decimal(curr['total_power_mw']) / Decimal(prev['total_power_mw']),
                peak_area_efficiency_improvement_pct=100 * (throughput_ratio / area_ratio - 1),
                energy_per_mac_reduction_pct=100 * (1 - curr['energy_pj_per_mac'] / prev['energy_pj_per_mac']),
                relative_utilization_at_equal_effective_area_efficiency=area_ratio / throughput_ratio,
            ))
    write_rows('normalized.csv', normalized)
    write_rows('scaling_steps.csv', steps)


if __name__ == '__main__':
    main()
