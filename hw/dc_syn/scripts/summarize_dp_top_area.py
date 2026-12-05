#!/usr/bin/env python3
"""Attribute area on the accepted N12 1.20 GHz dp_top mapping."""

import argparse
from collections import defaultdict
import csv
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re

from mapped_area_cones import Graph, load_library
from run_dc import ROOT, run_path


RUN_ID = 'dc_dp_top_12041740'
OUTPUT = ROOT / 'hw/lab/dp_top_area_breakdown/2026-12-04-v1/breakdown'
LABELS = {
    'unpack': 'Input unpacking',
    'mantissa': 'Shared mantissa multiplication',
    'scale_coeff': 'Scale coefficient multiplication',
    'csa_cpa': 'CSA and CPA accumulation',
    'local_align': 'Local alignment and E-pair preprocessing',
    'global_align': 'Global alignment and C alignment',
    'front_exponent': 'Front-end exponent processing',
    'group_sum_scale': 'Group sum, scaling and shared S5 logic',
    'group_norm': 'Group LZD and exponent correction',
    'output_round': 'FP32 normalization and rounding',
    'pipeline': 'Pipeline registers',
    'icg': 'Integrated clock gating',
    'shared': 'Shared and control logic',
}
MODULE_RULES = {
    'u_lane_unpack': ('unpack', 'A/B operand decoders and routing'),
    'u_c_unpack': ('unpack', 'C unpack and format decode'),
    'u_scale_unpack_a': ('unpack', 'A/B scale decoders'),
    'u_scale_unpack_b': ('unpack', 'A/B scale decoders'),
    'u_mantissa_mul_bank': ('mantissa', 'Shared lane mantissa product banks'),
    'u_scale_pair_mul': ('scale_coeff', 'Four 4×4 scale-coefficient multipliers'),
    'u_leaf_csa42': ('csa_cpa', 'Lane 4:2 compressor trees'),
    'u_cin_csa32': ('csa_cpa', 'Lane 3:2 carry-in compressors'),
    'u_final_sop_tree': ('csa_cpa', 'Final five-source CSA and CPA'),
    'u_local_alignment': ('local_align', 'Lane shifts, exponent delta and E-pair preprocessing'),
}
SHARED = ('shared', 'Control, routing and unresolved combinations')
STAGE = re.compile(r'ff_s[0-7]_s([1-8])_')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_csv(path, rows):
    with path.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def register_data(graph, pattern, min_index=0):
    selected = re.compile(pattern + r'_ff_storage_out_q_reg_(\d+)_$')
    return [pins['D'] for name, (_, pins) in graph.children.items()
            if (match := selected.search(name)) and int(match[1]) >= min_index and 'D' in pins]


def mapped_cones(netlist, library):
    bodies = dict(re.findall(r'\bmodule\s+(\w+)\s*\((.*?)\bendmodule', netlist.read_text(), re.S))
    recovered = {}
    anchors = defaultdict(int)

    def walk(reference, prefix=''):
        graph = Graph(bodies[reference], library)
        candidates = defaultdict(set)

        def add(category, detail, targets, stops=()):
            driven = [net for net in targets if net in graph.nodes]
            if not driven:
                raise ValueError(f'No mapped cut points for {prefix or "dp_top"}: {detail}')
            anchors[detail] += len(driven)
            for name in graph.cone(driven, stops):
                candidates[name].add((category, detail))

        if reference == 'dp_top':
            add('global_align', 'S6 shifts, common MAX, sign and C alignment',
                register_data(graph, r'ff_s5_s6_(?:leaf|cin_sum|fp_meta)'))
            add('output_round', 'S8 normalization, FP32 rounding, specials and INT32 output select',
                register_data(graph, r'ff_s7_s8_out_d'))
        elif reference.startswith('dp_lane_LOCAL_W27_'):
            add('front_exponent', 'Lane exponent add, MAX and input selection',
                register_data(graph, r'ff_s1_s2_exp_(?:thq|q23)'))
            add('csa_cpa', 'Lane carry-propagate add and SOP bit placement',
                register_data(graph, r'ff_s3_s4_sop_hi', min_index=4)
                + register_data(graph, r'ff_s3_s4_sop_lo'))
        elif reference.startswith('dp_group_LOCAL_W27_ANCHOR_W10_'):
            add('front_exponent', 'Group MAX, scale exponent and S3 anchor',
                graph.inputs['group_prod_exp_max']
                + register_data(graph, r'ff_s[12]_s[23]_(?:scale_exp|msb_exp)'))
            magnitude = graph.inputs['magnitude_d']
            add('group_sum_scale', 'S5 group sum, absolute value, 14×8 scale and format mux',
                magnitude + graph.inputs['negative_d'])
            add('group_norm', 'S5 leading-zero count and normalized anchor',
                register_data(graph, r'ff_s4_s5_float_meta'), stops=magnitude)
        for cell, owners in candidates.items():
            path = f'{prefix}/{cell}' if prefix else cell
            categories = {category for category, _ in owners}
            if len(owners) == 1:
                recovered[path] = next(iter(owners))
            elif categories == {'group_sum_scale', 'group_norm'}:
                recovered[path] = 'group_sum_scale', 'Shared S5 magnitude and normalization cone'
            else:
                recovered[path] = 'shared', 'Used by more than one functional cone'
        for instance, (child, _) in graph.children.items():
            if child in bodies:
                walk(child, f'{prefix}/{instance}' if prefix else instance)

    walk('dp_top')
    return recovered, dict(anchors)


def ownership(name, sequential, cones):
    parts = name.split('/')
    if any(part.startswith('clk_gate_') for part in parts):
        return 'icg', 'Integrated clock gate leaf cells'
    if sequential:
        stage = STAGE.search(name)
        return 'pipeline', f'S{stage[1]} registers' if stage else 'Other sequential cells'
    for part in parts[:-1]:
        if part in MODULE_RULES:
            return MODULE_RULES[part]
    return cones.get(name, SHARED)


def verify_hierarchy(path, summed):
    differences = {}
    for line in path.read_text().splitlines():
        fields = line.split()
        if not fields or fields[0] not in summed:
            continue
        name = fields[0]
        differences[name] = abs(summed[name] - Decimal(fields[1]))
    if differences.keys() != summed.keys() or max(differences.values()) > Decimal('0.0005'):
        raise ValueError('Leaf areas do not match the DC hierarchy report')
    return len(differences), max(differences.values())


def summarize(analysis, output=OUTPUT):
    run = run_path(RUN_ID)
    source = json.loads((analysis / 'source.json').read_text())
    summary = json.loads((run / 'summary.json').read_text())
    if (source['source_run'] != RUN_ID or source['status'] != 'PASS' or not summary['flow_pass']
            or source['export_id'] != summary['export_id'] or summary['frequency_mhz'] != 1200):
        raise ValueError('Expected the accepted 1.20 GHz dp_top area export')
    for name, expected in source['files_sha256'].items():
        if digest(analysis / name) != expected:
            raise ValueError(f'Export contents changed: {name}')
    for name, expected in source['source_hashes'].items():
        netlist = run / 'netlist' / name
        if digest(netlist) != expected or summary['power_input_sha256'][f'netlist/{name}'] != expected:
            raise ValueError(f'Mapped artifact changed: {name}')
    mapped = run / 'netlist/dp_top_mapped.v'
    cones, anchors = mapped_cones(mapped, load_library(analysis / 'lib_functions.tsv'))
    ancestors = defaultdict(Decimal)
    areas = defaultdict(Decimal)
    counts = defaultdict(int)
    seen = set()
    assignments = []
    with (analysis / 'leaf_area.tsv').open() as stream:
        for row in csv.DictReader(stream, delimiter='\t'):
            name = row['cell']
            area = Decimal(row['area_um2'])
            if name in seen or not area.is_finite() or area <= 0 or row['sequential'] not in ('true', 'false'):
                raise ValueError(f'Invalid leaf record: {row}')
            seen.add(name)
            category, detail = ownership(name, row['sequential'] == 'true', cones)
            areas[category, detail] += area
            counts[category, detail] += 1
            assignments.append(dict(cell=name, category=category, detail=detail, area_um2=area))
            parts = name.split('/')
            for depth in range(1, len(parts)):
                ancestors['/'.join(parts[:depth])] += area
    if cones.keys() - seen:
        raise ValueError('Mapped cone contains cells absent from accepted DDC')
    measured = Decimal(str(summary['area']['total_cell_area_um2']))
    total = sum(areas.values())
    delta = total - measured
    if len(seen) != sum(counts.values()) or abs(delta) > Decimal('0.0005'):
        raise ValueError(f'Leaf area total does not close: {total} vs {measured}')
    noncomb = sum(area for (category, _), area in areas.items() if category in ('pipeline', 'icg'))
    for value, key in ((noncomb, 'sequential_area_um2'), (total - noncomb, 'combinational_area_um2')):
        if abs(value - Decimal(str(summary['area'][key]))) > Decimal('0.0005'):
            raise ValueError(f'Area does not reconcile to DC {key}: {value}')
    ancestors['dp_top'] = total
    hierarchy_count, hierarchy_error = verify_hierarchy(run / 'reports/area_hierarchy.rpt', ancestors)
    details = [dict(category=category, detail=detail, cell_count=counts[category, detail],
                    area_um2=str(area), area_percent=float(area / total * 100))
               for (category, detail), area in sorted(areas.items())]
    rows = []
    for category, label in LABELS.items():
        area = sum(value for key, value in areas.items() if key[0] == category)
        rows.append(dict(category=category, label=label, area_um2=str(area),
                         area_percent=float(area / total * 100),
                         cell_count=sum(value for key, value in counts.items() if key[0] == category)))
    write_csv(output.with_suffix('.csv'), rows)
    write_csv(output.with_name(output.name + '_detail.csv'), details)
    assignment_path = analysis / 'functional_cell_assignment.csv'
    write_csv(assignment_path, assignments)
    manifest = dict(
        schema_version=1, status='PASS', dc_run=RUN_ID, top=summary['top'], export_id=summary['export_id'],
        period_ns=summary['clock_period_ns'], frequency_mhz=summary['frequency_mhz'],
        clock_gating=summary['clock_gating'], technology=summary['technology'],
        scope='Post-synthesis standard cells; before CTS and routing',
        measured_total_um2=str(measured), leaf_sum_um2=str(total), area_delta_um2=str(delta),
        leaf_combinational_um2=str(total - noncomb), leaf_noncombinational_um2=str(noncomb),
        leaf_count=len(seen), hierarchy_rows_checked=hierarchy_count,
        max_hierarchy_delta_um2=str(hierarchy_error),
        analysis_source=str(analysis.relative_to(ROOT)), source_manifest_sha256=digest(analysis / 'source.json'),
        source_artifact_sha256=source['source_hashes'], leaf_report_sha256=source['files_sha256']['leaf_area.tsv'],
        cell_assignment_sha256=digest(assignment_path), script_sha256=digest(Path(__file__)),
        mapped_combinational_cut_points=anchors, categories=rows, details=details,
    )
    output.with_suffix('.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
    print(f'{len(seen)} leaf cells, {total} µm², {hierarchy_count} hierarchy rows reconciled')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--analysis', required=True, type=Path, help='Accepted functional-area export directory')
    parser.add_argument('--output', type=Path, default=OUTPUT)
    args = parser.parse_args()
    summarize(args.analysis.resolve(), args.output)
