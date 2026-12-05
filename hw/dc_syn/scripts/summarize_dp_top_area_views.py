#!/usr/bin/env python3
"""Build complete-area and combinational-only views of the accepted dp_top."""

import argparse
from collections import Counter, defaultdict
import csv
from decimal import Decimal
import json
from pathlib import Path
import re

from summarize_dp_top_area import OUTPUT, ROOT, digest, write_csv


DEST = OUTPUT.with_name('data')
GROUPS = {
    'unpack': ('Unpack', ('unpack',)),
    'multiply': ('Mantissa multiply', ('mantissa',)),
    'align': ('Shift & align', ('local_align', 'global_align')),
    'accumulate': ('Accumulation & scaling', ('csa_cpa', 'scale_coeff', 'group_sum_scale', 'group_norm')),
    'fp32': ('FP32 output', ('output_round',)),
    'others': ('Others', ('front_exponent', 'shared')),
}
REG_FIELDS = {
    'unpack': ('s0_s1_scale_mag', 's0_s1_scale_exp', 's4_s5_c_fp_meta'),
    'multiply': ('s1_s2_prod_lo8', 's1_s2_prod_mid', 's1_s2_prod_hi6'),
    'align': ('s2_s3_leaf_hi', 's2_s3_leaf_lo', 's5_s6_leaf', 's5_s6_cin_sum', 's5_s6_fp_meta'),
    'accumulate': ('s1_s2_scale_coeff', 's2_s3_scale_coeff', 's3_s4_scale_coeff', 's3_s4_sop_lo',
                   's4_s5_mag_hi', 's4_s5_mag_mid', 's4_s5_mag_lo', 's4_s5_float_meta',
                   's6_s7_sum_hi', 's6_s7_sum_lo'),
    'fp32': ('s7_s8_out_d',),
}
FIELDS = {field: category for category, fields in REG_FIELDS.items() for field in fields}
REGISTER = re.compile(r'ff_(s\d_s\d_\w+?)_ff_storage_out_q_reg_(\d+)_$')


def register_owner(cell):
    match = REGISTER.search(cell)
    if not match:
        raise ValueError(f'Unexpected register in the accepted mapping: {cell}')
    field, index = match[1], int(match[2])
    if '/u_lane_unpack/' in cell:
        return 'unpack', f'{field} in u_lane_unpack'
    if field == 's1_s2_e_payload' and index < 32:
        return 'multiply', f'{field}[31:0]'
    if field == 's2_s3_ctrl' and '__u_lane/' in cell and 2 <= index <= 4:
        return 'align', f'{field}[4:2] in lane'
    if field == 's3_s4_sop_hi' and index >= 4:
        return 'accumulate', f'{field} SOP bits'
    if field == 's4_s5_flags' and index == 3:
        return 'accumulate', f'{field}[3] group sum sign'
    return FIELDS.get(field, 'others'), field


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=OUTPUT.with_suffix('.json'))
    parser.add_argument('--output', type=Path, default=DEST)
    args = parser.parse_args()
    source_report = args.source.resolve()
    source = json.loads(source_report.read_text())
    assignment = ROOT / source['analysis_source'] / 'functional_cell_assignment.csv'
    if source['status'] != 'PASS' or digest(assignment) != source['cell_assignment_sha256']:
        raise ValueError('Leaf assignments differ from the accepted area report')
    comb_groups = {detail: name for name, (_, details) in GROUPS.items() for detail in details}
    sizes = defaultdict(Decimal)
    registers = defaultdict(Decimal)
    register_counts = Counter()
    original = defaultdict(Decimal)
    seen = set()
    with assignment.open() as stream:
        for row in csv.DictReader(stream):
            cell, category = row['cell'], row['category']
            area = Decimal(row['area_um2'])
            if cell in seen or not area.is_finite() or area <= 0:
                raise ValueError(f'Invalid mapped cell: {cell}')
            seen.add(cell)
            original[category] += area
            if category == 'pipeline':
                group, field = register_owner(cell)
                component = 'register'
                registers[group, field] += area
                register_counts[group, field] += 1
            elif category == 'icg':
                group, component = 'others', 'icg'
            else:
                group, component = comb_groups[category], 'logic'
            sizes[group, component] += area

    expected = {row['category']: Decimal(row['area_um2']) for row in source['categories']}
    full_area = Decimal(source['leaf_sum_um2'])
    logic_area = Decimal(source['leaf_combinational_um2'])
    if (len(seen) != source['leaf_count'] or original != expected or sum(sizes.values()) != full_area
            or sum(value for (_, component), value in sizes.items() if component == 'logic') != logic_area):
        raise ValueError('Functional views do not reconcile with the accepted area report')

    rows = []
    for group, (label, _) in GROUPS.items():
        logic, register, icg = (sizes[group, component] for component in ('logic', 'register', 'icg'))
        total = logic + register + icg
        rows.append(dict(category=group, label=label, logic_um2=str(logic), register_um2=str(register),
                         icg_um2=str(icg), total_um2=str(total), logic_percent=float(logic / logic_area * 100),
                         total_percent=float(total / full_area * 100)))
    write_csv(args.output.with_suffix('.csv'), rows)
    data = dict(schema_version=1, dc_run=source['dc_run'], export_id=source['export_id'],
                frequency_mhz=source['frequency_mhz'], technology=source['technology']['pvt'],
                full_area_um2=str(full_area), logic_area_um2=str(logic_area),
                area_report=str(source_report.relative_to(ROOT)), area_report_sha256=digest(source_report),
                cell_assignment_sha256=source['cell_assignment_sha256'],
                script_sha256=digest(Path(__file__)),
                register_policy='Attribute dedicated payload registers to their producer; all ICG and remaining shared/control or transport registers in Others.',
                combinational_groups={group: details for group, (_, details) in GROUPS.items()},
                categories=rows, register_details=[dict(group=group, field=field, area_um2=str(area),
                                                       cell_count=register_counts[group, field])
                                                   for (group, field), area in sorted(registers.items())])
    args.output.with_suffix('.json').write_text(json.dumps(data, indent=2) + '\n')
    print(f'{len(seen)} cells reconciled: {full_area} µm² full area, {logic_area} µm² combinational')


if __name__ == '__main__':
    main()
