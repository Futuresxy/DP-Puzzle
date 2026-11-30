#!/usr/bin/env python3
"""Compare native K efficiencies with the retained H16 baseline."""
import argparse
import csv
import json
from pathlib import Path

from report_expansion_power import MODES, ROOT, audit_campaigns, digest, local, read

BASELINE = ROOT / 'hw/power/records/v19_six_architectures_20261110.csv'
DESIGNS = {4: 'T2H4Q8E16', 8: 'T4H8Q16E32', 16: 'T8H16Q32E64', 32: 'T16H32Q64E128'}


def check_scope(points):
    shapes = {}
    for point in points:
        native_h = point['cmodel_config']['k_fp16']
        mode = point['format']
        if (native_h not in DESIGNS or point['top'] != 'dp_top'
                or point['logical_k'] != native_h * 2 ** MODES.index(mode)):
            raise ValueError('Unexpected native K workload scope')
        shapes.setdefault(native_h, []).append(mode)
    if any(sorted(modes) != sorted(MODES) for modes in shapes.values()):
        raise ValueError('A native K profile requires all three unique precision measurements')


def normalize(native_h, mode, measured, status):
    length = native_h * 2 ** MODES.index(mode)
    row = dict(design=DESIGNS[native_h], k_fp16=native_h, format=mode, logical_k=length,
               status=status, area_um2=None, internal_mw=None, switching_mw=None, dynamic_mw=None,
               static_mw=None, total_mw=None, pj_per_mac=None, peak_tflops_per_mm2=None,
               tops_per_watt=None, dc_run=None, export_id=None, campaign=None)
    if measured is not None:
        for field in ('area_um2', 'internal_mw', 'switching_mw', 'dynamic_mw', 'static_mw',
                      'total_mw', 'pj_per_mac'):
            row[field] = float(measured[field])
        for field in ('dc_run', 'export_id', 'campaign'):
            row[field] = measured[field]
        # 1 GHz, II=1, 2 OP/MAC. The area efficiency is for this row's mode.
        row['peak_tflops_per_mm2'] = 2000 * length / row['area_um2']
        row['tops_per_watt'] = 2 / row['pj_per_mac']
    return row


def generate(campaigns, output, pending_status):
    with BASELINE.open() as stream:
        baseline = {row['format']: row for row in csv.DictReader(stream) if row['top'] == 'dp_top'}
    if set(baseline) != set(MODES):
        raise ValueError('Retained baseline is incomplete')
    new = {}
    audited = None
    if campaigns:
        audited, _ = audit_campaigns(campaigns, check_scope)
        h16_dc = read(local(baseline['bf16']['dc_run']) / 'inputs/resolved.json')
        for result in audited['results']:
            dc = read(local(result['dc_run']) / 'inputs/resolved.json')
            native_h = dc['gate']['parameters']['K_FP16']
            if (native_h not in DESIGNS or dc['technology'] != h16_dc['technology']
                    or dc['constraints'] != h16_dc['constraints']):
                raise ValueError('PVT/library/final DC constraints differ from the H16 baseline')
            new[native_h, result['format']] = result
    rows = []
    for native_h in DESIGNS:
        for mode in MODES:
            measured = new.get((native_h, mode))
            status = 'measured'
            if measured is None and native_h == 16:
                measured, status = baseline[mode], 'retained_measured_baseline'
            elif measured is None:
                status = pending_status
            rows.append(normalize(native_h, mode, measured, status))
    result = dict(condition='N12 TT 0.7V 85C, 1GHz, ICG, L8 II1, before CTS/routing',
                  power_workload='Qwen3-8B MLP down_proj; same samples and C; native-K prefixes',
                  baseline=dict(source=str(BASELINE.relative_to(ROOT)), sha256=digest(BASELINE)),
                  new_power_evidence=audited, results=rows)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.with_suffix('.json').write_text(json.dumps(result, indent=2) + '\n')
    with output.with_suffix('.csv').open('w') as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--campaign', action='append', default=[])
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--pending-status', default='pending_measurement',
                        choices=('pending_measurement', 'blocked_dc_startup'))
    args = parser.parse_args()
    generate(args.campaign, args.output, args.pending_status)
