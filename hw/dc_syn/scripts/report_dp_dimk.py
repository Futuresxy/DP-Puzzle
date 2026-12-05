#!/usr/bin/env python3
"""Check and aggregate five same-corner dp_top DIMK mappings and their RTL receipts."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import re

from report_dc import analyze
from run_dc import run_path


ROOT = Path(__file__).resolve().parents[3]
CASES = (4, 8, 16, 32, 64)
WORK = ROOT / 'test/runs/dp_top_eval/dimk_20261204'
OUTPUT = ROOT / 'hw/lab/dp_top_dimk/2026-12-04-v1/data'
BASELINE = 'dc_dp_top_12041319'


def read(path):
    return json.loads(path.read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def area_evidence(k, run, data, inputs):
    if data['synthesis_valid']:
        return 'validated_mapping'
    # Retain the K64 standard-cell area with an explicit timing qualification.
    # The synthesis and power gates continue to reject this run.
    check = (run / 'reports/check_timing.rpt').read_text()
    diagnostics = re.findall(r'^\s*(?:warning|error|fatal)\s*:.*$', check, re.I | re.M)
    measured = analyze(run, inputs)
    if (k != 64 or measured['errors'] != ['Timing checks missing or contain warnings; review unconstrained endpoints']
            or data['errors'] != measured['errors'] or 'DP_TIMING_CHECKS_BEGIN' not in check
            or 'DP_TIMING_CHECKS_END' not in check or len(diagnostics) != 1
            or not diagnostics[0].strip().endswith('(TIM-134)')
            or any(data[key] != measured[key] for key in ('area', 'setup', 'hold', 'netlist_files'))):
        raise ValueError(f'No independently checked mapped area for K={k}: {run}')
    return 'mapped_with_tim_134'


def hierarchical_area(path, groups, total):
    text = path.read_text()
    direct = {name: (float(area), reference) for name, area, reference in re.findall(
        r'^(g_group_\d+__g_base_u_group_unit|u_[A-Za-z_0-9]+)[ \t]+(\d+\.\d+)[ \t]+.*?[ \t]+(\S+)[ \t]*$',
        text, re.MULTILINE)}
    names = [f'g_group_{index}__g_base_u_group_unit' for index in range(groups)]
    if set(name for name in direct if name.startswith('g_group_')) != set(names):
        raise ValueError(f'Group hierarchy inventory differs: {path}')
    sources = groups + 1
    sum_width = 37 + groups.bit_length()
    expected_refs = {'u_global_alignment': f'dp_global_align_N{sources}_MAG_W36_',
                     'u_final_sop_tree': f'dp_final_csa_sum_N{sources}_W37_USE_CIN1',
                     'u_fp32_output': f'dp_fp32_round_SUM_W{sum_width}_'}
    for name, reference in expected_refs.items():
        if not direct[name][1].startswith(reference):
            raise ValueError(f'Wrong generated module for {name}: {direct[name][1]}')
    areas = dict(base_group_um2=sum(direct[name][0] for name in names),
                 global_align_um2=direct['u_global_alignment'][0], csa_cpa_um2=direct['u_final_sop_tree'][0],
                 fp32_round_um2=direct['u_fp32_output'][0], c_unpack_um2=direct['u_c_unpack'][0])
    areas['top_other_um2'] = total - sum(areas.values())
    if any(area < 0 for area in areas.values()):
        raise ValueError(f'Hierarchical area exceeds total: {path}')
    return {name: round(area, 6) for name, area in areas.items()}


def measure(k, run_id, reference, verification):
    if not re.fullmatch(r'dc_dp_top_\d{8}', run_id):
        raise ValueError(f'Unexpected DIMK run ID: {run_id}')
    run = run_path(run_id)
    data = read(run / 'summary.json')
    inputs = read(run / 'inputs/resolved.json')
    groups = k // 4
    ratio = data['ratio']
    if (data['top'] != 'dp_top' or ratio['num_base_groups'] != groups
            or any(ratio[key] for key in ('num_qe_groups', 'num_q_groups', 'num_e_groups'))
            or ratio['enable_int8'] != 1 or not data['clock_gating']):
        raise ValueError(f'Invalid full-mode configuration for K={k}')
    if any(inputs[key] != reference[key] for key in ('constraints', 'technology', 'target_dbs')):
        raise ValueError(f'Inconsistent N12 DC constraints or library for K={k}')
    if (data['export_id'] != reference['gate']['export_id']
            or data['rtl_fingerprint'] != reference['gate']['rtl_fingerprint']
            or data['parameters']['LOCAL_W'] != 27 or data['parameters']['GLOBAL_W'] != 37):
        raise ValueError(f'Inconsistent frozen RTL or datapath widths for K={k}')
    receipt = verification / f'k{k}' / 'summary.json'
    rtl = read(receipt)
    verdict = rtl['mpfr_verdict']
    buckets = verdict['formats']['bf16']['buckets']
    if (rtl['export_id'] != data['export_id'] or not rtl['all_protocol_pass'] or len(rtl['formats_run']) != 11
            or not (verdict['all_int_exact'] and verdict['all_special_pass'])
            or rtl['results']['bf16']['k_elems'] != k
            or any(buckets[category]['hit_0ulp'] != 1.0
                   for category in ('normals', 'subnormals', 'cancel', 'swamping'))):
        raise ValueError(f'Invalid DIMK verification receipt: {receipt}')
    evidence = area_evidence(k, run, data, inputs)
    if data['synthesis_valid']:
        for name, expected in data['power_input_sha256'].items():
            if digest(run / name) != expected:
                raise ValueError(f'Mapped artifact changed: {run_id}/{name}')
    area = data['area']['total_cell_area_um2']
    hier = run / 'reports/area_hierarchy.rpt'
    critical = data['critical_setup_path']
    netlist = run / 'netlist/dp_top_mapped.v'
    hold = (run / 'reports/timing_hold.rpt').read_text()
    hold_start = re.search(r'^\s*Startpoint:\s+(\S+)', hold, re.MULTILINE)
    hold_end = re.search(r'^\s*Endpoint:\s+(\S+)', hold, re.MULTILINE)
    repair = data.get('hold_repair') or data.get('timing_repair') or data.get('design_rule_repair') or {}
    return dict(
        bf16_k=k, base_groups=groups, global_sources=groups + 1, csa_operands=groups + 2,
        s7_sum_width=37 + groups.bit_length(), area_um2=area, area_per_bf16_mac_per_cycle_um2=area / k,
        **hierarchical_area(hier, groups, area), frequency_mhz=data['frequency_mhz'],
        peak_bf16_gmac_per_s_at_passed_clock=k * data['frequency_mhz'] / 1000 if data['flow_pass'] else None,
        setup_slack_ps=data['setup']['worst_reported_slack_ns'] * 1000,
        hold_slack_ps=data['hold']['worst_reported_slack_ns'] * 1000,
        setup_tns_ns=data['setup']['tns_ns'], hold_tns_ns=data['hold']['tns_ns'],
        setup_violations=data['setup']['violating_paths'], hold_violations=data['hold']['violating_paths'],
        flow_pass=data['flow_pass'], synthesis_valid=data['synthesis_valid'],
        area_evidence=evidence, timing_coverage=data['unconstrained_endpoints_status'],
        lvt_percent=data['multi_vt']['measured_nonblackbox_cell_percent'],
        electrical_violations=len(data['electrical_violations']), run_id=run_id,
        repair_from=repair.get('source_run'), export_id=data['export_id'],
        dc_verification_receipt=data['verify_run'], dimk_rtl_receipt=str(receipt.relative_to(ROOT)),
        dimk_rtl_receipt_sha256=digest(receipt), verification_cases=rtl['total_cases'],
        bf16_directed_cases=rtl['results']['bf16']['n_cases'] - buckets['real_qwen3_8b']['n'],
        bf16_hit_1ulp=buckets['real_qwen3_8b']['hit_1ulp'], bf16_max_ulp=buckets['real_qwen3_8b']['max_ulp'],
        critical_capture_stage=next((s for s, path in data['stage_setup_paths'].items() if path == critical), None),
        critical_startpoint=critical['startpoint'], critical_endpoint=critical['endpoint'],
        hold_startpoint=hold_start[1] if hold_start else None, hold_endpoint=hold_end[1] if hold_end else None,
        mapped_verilog=str(netlist.relative_to(ROOT)), mapped_verilog_sha256=digest(netlist),
        area_report_sha256=digest(hier), check_timing_sha256=digest(run / 'reports/check_timing.rpt'),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--point', action='append', metavar='K=RUN_ID', required=True)
    parser.add_argument('--verification', type=Path, default=WORK)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    args = parser.parse_args()
    run_ids = {16: BASELINE}
    for item in args.point:
        k, run = item.split('=', 1)
        run_ids[int(k)] = run
    if set(run_ids) != set(CASES):
        raise ValueError('Expected the five BF16 K points')
    baseline = read(run_path(run_ids[16]) / 'inputs/resolved.json')
    rows = [measure(k, run_ids[k], baseline, args.verification.resolve()) for k in CASES]
    for index, row in enumerate(rows):
        parent = rows[index - 1] if index else None
        row['marginal_area_per_added_mac_per_cycle_um2'] = (
            (row['area_um2'] - parent['area_um2']) / (row['bf16_k'] - parent['bf16_k']) if parent else None)
        efficiency = 2 * row['bf16_k'] * row['frequency_mhz'] / row['area_um2']
        row['target_area_efficiency_tflops_per_mm2'] = efficiency
        row['passed_area_efficiency_tflops_per_mm2'] = efficiency if row['flow_pass'] else None
    verification = args.verification.resolve() / 'dataset_power_multik_v1/manifest.json'
    report = dict(schema_version=1, status='measured_with_timing_qualification',
                  scope='Full-mode homogeneous dp_top scaling',
                  constraints=baseline['constraints'], technology=baseline['technology'],
                  core_export_id=baseline['gate']['core_export_id'],
                  dataset_manifest=str(verification.relative_to(ROOT)), dataset_manifest_sha256=digest(verification),
                  latency_cycles=8, initiation_interval_cycles=1, measurements=rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.with_suffix('.json').write_text(json.dumps(report, indent=2) + '\n')
    with args.output.with_suffix('.csv').open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    for row in rows:
        print(row['bf16_k'], row['run_id'], row['area_um2'], row['flow_pass'])


if __name__ == '__main__':
    main()
