#!/usr/bin/env python3
"""Freeze and validate the two combinational multiplier-area probes."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
from itertools import product
import json
from pathlib import Path
import random
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

LAB = Path(__file__).resolve().parent
ROOT = LAB.parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from rtl_gate import rtl_fingerprint

SEED = 20261201
RANDOM_PER_FORMAT = 4096
RTL = ROOT / 'src/verilog'
HEADER = RTL / 'parameter/dp_defs.vh'
MULTIPLIER = RTL / 'arithmetic/dp_mul_unsigned.v'
BENCH = LAB / 'dp_mul_compare_tb.v'
SOURCES = {
    'dp_mul_compare_dp': [MULTIPLIER, RTL / 'lane/dp_mul_unit.v',
                          RTL / 'lane/dp_mantissa_bank.v', LAB / 'dp_mul_compare_dp.v'],
    'dp_mul_compare_tfr': [MULTIPLIER, LAB / 'dp_mul_compare_tfr.v'],
}
# Datatype, live bit positions per operand, field width, encodable coefficients.
MODES = {
    'tf32': (0, (0,), 11, range(2048)),
    'fp16': (1, (0, 16), 11, range(2048)),
    'bf16': (2, (0, 16), 8, range(256)),
    'mxfp8_e4m3': (3, (0, 4, 16, 20), 4, range(16)),
    'mxfp8_e5m2': (4, (0, 4, 16, 20), 4, range(0, 16, 2)),
    'mxfp4': (7, tuple(range(0, 32, 4)), 3, range(8)),
    'nvfp4': (8, tuple(range(0, 32, 4)), 3, range(8)),
    'int8': (10, (0, 8, 16, 24), 8, range(129)),
}
PRODUCT_WIDTHS = (22, 22, 16, 16, 8, 8, 8, 8)
E2M1_COEFFICIENT = (0, 1, 2, 3, 4, 6, 8, 12)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2) + '\n')


def pack_operand(values, offsets, width, noise):
    field_mask = (1 << width) - 1
    return noise ^ sum(((noise >> offset & field_mask) ^ value) << offset
                       for value, offset in zip(values, offsets))


def pack_products(products):
    packed = 0
    offset = 0
    for value, width in zip(products, PRODUCT_WIDTHS):
        packed |= value << offset
        offset += width
    return packed


def generate_vectors(path):
    rng = random.Random(SEED)
    rows = []
    counts = Counter()
    for name, (datatype, offsets, width, coefficients) in MODES.items():
        lane_count = len(offsets)
        pairs = [(tuple(rng.choice(coefficients) for _ in offsets),
                  tuple(rng.choice(coefficients) for _ in offsets)) for _ in range(RANDOM_PER_FORMAT)]
        # Exhaust the narrow input pairs independently in every active lane. Sweep endpoints for T/H.
        directed = (0, 1, coefficients[len(coefficients) // 2], coefficients[-1]) if name in (
            'tf32', 'fp16', 'bf16') else coefficients
        for a_index, b_index in product(range(len(directed)), repeat=2):
            pairs.append((tuple(directed[(a_index + lane) % len(directed)] for lane in range(lane_count)),
                          tuple(directed[(b_index + 3 * lane) % len(directed)] for lane in range(lane_count))))
        for a_values, b_values in pairs:
            a_packed = pack_operand(a_values, offsets, width, rng.getrandbits(32))
            b_packed = pack_operand(b_values, offsets, width, rng.getrandbits(32))
            if width == 3:
                a_values = [E2M1_COEFFICIENT[code] for code in a_values]
                b_values = [E2M1_COEFFICIENT[code] for code in b_values]
            expected = pack_products(a * b for a, b in zip(a_values, b_values))
            rows.append(f'{datatype:x} 1 {a_packed:08x} {b_packed:08x} {expected:027x}\n')
            counts[name] += 1
        rows.append(f'{datatype:x} 0 ffffffff ffffffff {0:027x}\n')
        counts['disabled'] += 1

    legal_types = {mode[0] for mode in MODES.values()}
    for datatype in sorted(set(range(16)) - legal_types):
        rows.append(f'{datatype:x} 1 ffffffff ffffffff {0:027x}\n')
        counts['excluded_datatype'] += 1
    path.write_text(f'{len(rows)}\n' + ''.join(rows))
    return dict(counts)


def freeze(top, sources, commit):
    export_root = ROOT / 'hw/rtl'
    with TemporaryDirectory(prefix='.mul_compare_', dir=export_root) as temp:
        staging = Path(temp) / 'payload'
        (staging / 'src').mkdir(parents=True)
        for source in (HEADER, *sources):
            shutil.copyfile(source, staging / 'src' / source.name)
        (staging / 'files.f').write_text(''.join(f'src/{source.name}\n' for source in sources))
        fingerprint = rtl_fingerprint(staging)
        export = export_root / f'Lab_mul_compare_{top.removeprefix("dp_mul_compare_")}_{fingerprint[:16]}'
        manifest_path = export / 'manifest.json'
        if not export.exists():
            (staging / 'README.md').write_text(
                f'# {export.name}\n\nTop `{top}`. Pure combinational Verilog-2005. '
                'Use `files.f` relative to this directory with `src/` as the include directory. '
                'Provenance and the simulation receipt are in `manifest.json`.\n')
            write_json(staging / 'manifest.json', dict(
                schema='dp_mul_compare_v1', export_id=export.name, top=top, status='generated',
                source_language='verilog', rtl_fingerprint=fingerprint, source_commit=commit,
                created_utc=datetime.now(timezone.utc).isoformat(),
                interface=dict(clock_port=None, reset_port=None, latency_cycles=0),
                files=[dict(path=f'src/{source.name}', source_file=source.relative_to(ROOT).as_posix(),
                            role='header' if source == HEADER else 'source') for source in (*sources, HEADER)]))
            staging.rename(export)
    manifest = json.loads(manifest_path.read_text())
    if manifest['top'] != top or manifest['rtl_fingerprint'] != fingerprint or rtl_fingerprint(export) != fingerprint:
        raise RuntimeError(f'Unexpected frozen RTL contents in {export}')
    return export, manifest


def run_logged(command, cwd, log):
    result = subprocess.run(command, cwd=cwd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    log.write_text(result.stdout)
    if result.returncode:
        raise RuntimeError(f'{command[0]} exited with {result.returncode}. See {log}')
    return result.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--iverilog', default='iverilog')
    parser.add_argument('--vvp', default='vvp')
    args = parser.parse_args()
    run = ROOT / 'test/runs/mul_compare' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    run.mkdir(parents=True, exist_ok=False)
    bench_copy = run / BENCH.name
    shutil.copyfile(BENCH, bench_copy)
    vector_file = run / 'vectors.txt'
    coverage = generate_vectors(vector_file)
    count = sum(coverage.values())
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    simulator = run_logged([args.iverilog, '-V'], ROOT, run / 'iverilog-version.log').splitlines()[0]
    manifests = []
    results = []
    for top, sources in SOURCES.items():
        export, manifest = freeze(top, sources, commit)
        executable = run / f'{top}.vvp'
        compile_command = [args.iverilog, '-g2005', '-Isrc', f'-DDUT={top}', '-s', 'dp_mul_compare_tb',
                           '-o', str(executable), '-f', 'files.f', str(bench_copy)]
        sim_command = [args.vvp, str(executable), f'+VECTORS={vector_file}']
        run_logged(compile_command, export, run / f'{top}-compile.log')
        sim_log = run / f'{top}-simulation.log'
        output = run_logged(sim_command, export, sim_log)
        if f'PASS {count} vectors' not in output.splitlines() or rtl_fingerprint(export) != manifest['rtl_fingerprint']:
            raise RuntimeError(f'RTL verification failed for {top}. See {sim_log}')
        results.append(dict(export_id=export.name, top=top, rtl_fingerprint=manifest['rtl_fingerprint'],
                            compile_command=compile_command, simulation_command=sim_command,
                            log=sim_log.relative_to(ROOT).as_posix(), count=count, status='passed'))
        manifests.append((export / 'manifest.json', manifest))
        print(f'{export.name}: PASS {count} vectors', flush=True)

    receipt = run / 'verification.json'
    write_json(receipt, dict(schema='dp_mul_compare_v1', status='passed', simulator=simulator,
                             seed=SEED, coverage=coverage, vectors_sha256=sha256(vector_file),
                             testbench_sha256=sha256(bench_copy), results=results))
    for path, manifest in manifests:
        manifest.update(status='passed', verification=receipt.relative_to(ROOT).as_posix())
        write_json(path, manifest)
    print(receipt.relative_to(ROOT))


if __name__ == '__main__':
    main()
