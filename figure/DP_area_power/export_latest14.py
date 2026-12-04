#!/usr/bin/env python3
"""Pivot the accepted 1 GHz DP measurements into one plotting row per profile."""

import csv
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCE = ROOT / 'hw/power/records/latest_14_dp_n12_1000mhz_20261204.json'
OUTPUT = HERE / 'latest14_area_power_20261204.csv'
FORMATS = ('bf16', 'mxfp8_e4m3', 'mxfp4_e2m1')
METRICS = ('native_k', 'dynamic_mw', 'static_mw', 'total_mw', 'pj_per_mac')


def main():
    catalog = json.loads(SOURCE.read_text())
    source_rows = catalog['profiles']
    if len({row['profile'] for row in source_rows}) != len(source_rows) or len(source_rows) != 14:
        raise ValueError('Expected 14 distinct accepted profiles')
    pvt = catalog['technology']['pvt']
    rows = []
    point_count = 0
    for source in source_rows:
        area = source['area']['total_cell_area_um2']
        points = {point['format']: point for point in source['points']}
        if (not source['flow_pass'] or not points or set(points) - set(FORMATS)
                or len(points) != len(source['points'])):
            raise ValueError(f"Invalid compatible precision points for {source['profile']}")
        for point in points.values():
            if (point['status'] != 'PASS' or point['frequency_mhz'] != 1000 or point['area_um2'] != area
                    or point['dc_run_id'] != source['run_id'] or point['export_id'] != source['export_id']):
                raise ValueError(f"DC and power evidence disagree for {source['profile']}")
        point_count += len(points)
        native = [points.get(fmt, {}).get('native_k', 0) for fmt in FORMATS]
        row = dict(profile=source['profile'], top=source['top'],
                   ratio=':'.join(f'{capacity / 16:g}' for capacity in native),
                   h_native=native[0], q_native=native[1], e_native=native[2],
                   **{f'{group.lower()}_groups': count for group, count in source['ratio'].items()},
                   area_um2=area, frequency_mhz=1000, **pvt, clock_gating=True,
                   dc_run_id=source['run_id'], export_id=source['export_id'])
        for fmt in FORMATS:
            row.update({f'{fmt}_{metric}': points.get(fmt, {}).get(metric) for metric in METRICS})
        rows.append(row)
    if point_count != 37:
        raise ValueError(f'Expected 37 measured points, found {point_count}')
    with OUTPUT.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    print(f'{OUTPUT.relative_to(ROOT)}: {len(rows)} profiles, {point_count} measurements')


if __name__ == '__main__':
    main()
