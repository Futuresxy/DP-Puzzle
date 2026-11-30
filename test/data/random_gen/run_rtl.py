#!/usr/bin/env python3
"""Replay a verified random-suite manifest on frozen dp_top Verilog."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

from suite import (CASES_PER_FORMAT, CONFIG, FLOAT_QUOTAS, INT_QUOTAS, ROOT, SCHEMA,
                   SEEDS, TOTAL_CASES, format_directory, logical_k)

import run_verilog as rtl
from adapters.cmodel import evaluate, read_inputs, sha256
from adapters.rtl import snapshot
from dp_rtl_gate import payload
from reference.exact import DTYPES, ulp_distance


def validate_manifest(dataset):
    path = dataset / 'manifest.json'
    manifest = json.loads(path.read_text())
    if (manifest['schema'], manifest['config'], tuple(manifest['seeds'])) != (SCHEMA, CONFIG, SEEDS):
        raise ValueError('Dataset schema, width configuration or seed set differs from this suite')
    for source, digest in manifest['sources'].items():
        if sha256(ROOT / source) != digest:
            raise ValueError(f'Generator or reference source changed: {source}')
    modes = [row['format'] for row in manifest['formats']]
    if sorted(modes) != sorted(DTYPES) or manifest['count'] != TOTAL_CASES:
        raise ValueError('Dataset format coverage or total count differs from this suite')
    return manifest['formats']


def replay_format(dataset, entry, exe):
    mode = entry['format']
    try:
        relative = format_directory(mode)
        if (entry['path'], entry['count']) != (relative.as_posix(), CASES_PER_FORMAT):
            raise ValueError('Corpus path or count differs from the suite')
        path = dataset / relative
        manifest_path = path / 'manifest.json'
        if sha256(manifest_path) != entry['sha256']:
            raise ValueError(f'Corpus manifest fingerprint mismatch: {manifest_path}')
        manifest = json.loads(manifest_path.read_text())
        if (manifest['schema'], manifest['format'], manifest['logical_k'],
                manifest['config'], manifest['count']) != (
                SCHEMA, mode, logical_k(mode), CONFIG, CASES_PER_FORMAT):
            raise ValueError('Corpus identity differs from the suite')
        for name in ('inputs.txt', 'expected.jsonl'):
            if sha256(path / name) != manifest['files'][name]:
                raise ValueError(f'Corpus file fingerprint mismatch: {path / name}')

        k, requests = read_inputs(path / 'inputs.txt')
        expected = [json.loads(line) for line in (path / 'expected.jsonl').read_text().splitlines()]
        ids = list(range(CASES_PER_FORMAT))
        if (k != CONFIG['k_fp16'] or [row['id'] for row in requests] != ids
                or any(row['a_datatype'] != DTYPES[mode] or not rtl.legal_tuple(row) for row in requests)
                or [row['id'] for row in expected] != ids
                or any((row['c_datatype'], row['last']) != (gold['d_datatype'], gold['last'])
                       for row, gold in zip(requests, expected))):
            raise ValueError('Packed requests or expected results do not match the manifest')
        quotas = INT_QUOTAS if mode == 'int8' else FLOAT_QUOTAS
        count = sum(quotas.values())
        blocks = manifest['blocks']
        if [(block['seed'], block['first_id'], block['count'], block['strata']) for block in blocks] != [
                (seed, index * count, count, quotas) for index, seed in enumerate(SEEDS)]:
            raise ValueError('Seed blocks do not match the suite')
        for block in blocks:
            first = block['first_id']
            if Counter(row['stratum'] for row in expected[first:first + count]) != quotas:
                raise ValueError(f'Expected strata differ from the manifest for seed {block["seed"]}')

        result = rtl.campaign(mode, k, CONFIG['local_shift_mag_width'],
                              CONFIG['global_signed_align_width'], requests, exe,
                              source=path / 'inputs.txt', expected=expected)
        observed = (ROOT / result['results_path']).read_text().splitlines()
        cmodel = evaluate(requests, config=CONFIG, run_dir=(ROOT / result['results_path']).parent)
        cmodel_mismatches = [dict(id=gold['id'], want=gold['d'], got=value['d'])
                            for gold, value in zip(expected, cmodel) if gold['d'] != value['d']]
        samples = [(gold, int(line.split()[1], 16), mode == 'int8')
                   for gold, line in zip(expected, observed)]
        return dict(format=mode, count=len(samples), files=manifest['files'],
                    corpus_manifest_sha256=entry['sha256'], evidence=result,
                    cmodel_mismatch_count=len(cmodel_mismatches),
                    cmodel_mismatches=cmodel_mismatches[:10]), samples
    except (AssertionError, KeyError, RuntimeError, ValueError, OSError) as error:
        return dict(format=mode, count=0, error=str(error)), []


def output_class(bits):
    exponent = (bits >> 23) & 255
    fraction = bits & 0x7FFFFF
    if exponent == 0:
        return 'subnormal' if fraction else 'zero'
    if exponent == 255:
        return 'nan' if fraction else 'infinity'
    return 'normal'


def percentile(histogram, percent):
    count = sum(histogram.values())
    if not count:
        return None
    rank = (percent * count + 99) // 100
    for ulp, occurrences in sorted(histogram.items()):
        rank -= occurrences
        if rank <= 0:
            return ulp


def summarize(samples):
    outputs, histogram, counters = Counter(), Counter(), Counter()
    for gold, actual, integer in samples:
        expected = int(gold['exact_fp32_or_int32'], 16)
        exact = actual == expected
        counters['math_exact'] += exact
        counters['local_loss'] += gold['local_loss']
        counters['global_loss'] += gold['global_loss']
        if integer:
            outputs['integer'] += 1
            continue
        ref_class = output_class(expected)
        rtl_class = output_class(actual)
        outputs[ref_class] += 1
        if ref_class in ('normal', 'subnormal', 'zero'):
            counters['math_finite_count'] += 1
            counters['math_finite_exact'] += exact
            if rtl_class in ('normal', 'subnormal', 'zero'):
                histogram[ulp_distance(actual, expected)] += 1
        if ref_class in ('infinity', 'nan') or rtl_class in ('infinity', 'nan'):
            counters['nonfinite_math_bit_mismatches'] += not exact
        counters['nonzero_math_to_zero'] += ref_class in ('normal', 'subnormal') and rtl_class == 'zero'
    count = len(samples)
    return dict(count=count, math_exact=counters['math_exact'],
                math_exact_pct=100 * counters['math_exact'] / count if count else None,
                math_finite_count=counters['math_finite_count'],
                math_finite_exact=counters['math_finite_exact'],
                fp32_ulp_count=sum(histogram.values()), max_ulp=max(histogram, default=None),
                p99_ulp=percentile(histogram, 99), math_output_classes=dict(outputs),
                fp32_ulp_histogram=dict(sorted(histogram.items())),
                nonfinite_math_bit_mismatches=counters['nonfinite_math_bit_mismatches'],
                nonzero_math_to_zero=counters['nonzero_math_to_zero'],
                local_loss=counters['local_loss'], global_loss=counters['global_loss'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', type=Path, required=True)
    parser.add_argument('--verilator', default=os.environ.get('VERILATOR', 'verilator'))
    parser.add_argument('--workers', type=int, default=8)
    args = parser.parse_args()
    dataset = args.dataset.resolve()
    formats = validate_manifest(dataset)
    now = datetime.now(timezone.utc)
    rtl.RUN = ROOT / 'test/runs/verilog' / f'{now.strftime("%Y%m%dT%H%M%S%fZ")}-stratified'
    rtl.RUN.mkdir(parents=True, exist_ok=False)
    print(f'Run: {rtl.RUN.relative_to(ROOT)}', flush=True)
    rtl.VERILATOR = args.verilator
    rtl.EXPORT, rtl.SOURCE_LIST = snapshot('verilog', diagnostic=True)
    _, rtl_fingerprint, _ = payload(rtl.EXPORT, ROOT)
    exe = rtl.compile_tb(CONFIG['k_fp16'], CONFIG['local_shift_mag_width'],
                         CONFIG['global_signed_align_width'], capacity=CASES_PER_FORMAT)
    all_samples, by_stratum, by_format = [], defaultdict(list), defaultdict(list)
    records = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for record, samples in pool.map(lambda entry: replay_format(dataset, entry, exe), formats):
            records.append(record)
            if record.get('error') or record['cmodel_mismatch_count']:
                print(f'FAIL {record["format"]}: '
                      f'{record.get("error") or record["cmodel_mismatches"]}', flush=True)
            all_samples.extend(samples)
            by_format[record['format']].extend(samples)
            for sample in samples:
                by_stratum[sample[0]['stratum']].append(sample)

    _, final_fingerprint, _ = payload(rtl.EXPORT, ROOT)
    if final_fingerprint != rtl_fingerprint:
        raise RuntimeError('RTL inputs changed during replay')
    passed = (len(all_samples) == TOTAL_CASES
              and not any(row.get('error') or row['cmodel_mismatch_count'] for row in records))
    report = dict(status='passed' if passed else 'failed', config=CONFIG, seeds=SEEDS, rtl_top='dp_top',
                  export_id=rtl.EXPORT.name, rtl_fingerprint=rtl_fingerprint, latency=8, ii=1,
                  dataset=str(dataset.relative_to(ROOT)),
                  dataset_manifest_sha256=sha256(dataset / 'manifest.json'),
                  runner_sha256=sha256(__file__),
                  cmodel_sha256=sha256(ROOT / 'src/cmodel/build/dp_cmodel_cli'),
                  rtl_runner_sha256=sha256(rtl.__file__), testbench_sha256=sha256(rtl.TESTBENCH),
                  git=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                  simulator=subprocess.check_output([args.verilator, '--version'], text=True).strip(),
                  command=sys.argv, started_utc=now.isoformat(),
                  finished_utc=datetime.now(timezone.utc).isoformat(),
                  overall=summarize(all_samples), by_format={},
                  by_stratum={key: summarize(rows) for key, rows in by_stratum.items()}, replayed_formats=records)
    for mode, samples in by_format.items():
        strata = defaultdict(list)
        for sample in samples:
            strata[sample[0]['stratum']].append(sample)
        report['by_format'][mode] = summarize(samples) | dict(
            by_stratum={key: summarize(rows) for key, rows in strata.items()})
    path = rtl.RUN / 'stratified-summary.json'
    path.write_text(json.dumps(report, indent=2) + '\n')
    total = report['overall']
    print(f'{report["status"]}: RTL/finite-window reference {total["count"]}/{TOTAL_CASES}; '
          f'math exact {total["math_exact"]}/{total["count"]}; max ULP={total["max_ulp"]}',
          flush=True)
    print(f'Report: {path.relative_to(ROOT)}', flush=True)
    if not passed:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
