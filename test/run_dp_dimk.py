#!/usr/bin/env python3
"""Generate native-K reference inputs and verify the unmodified full-mode dp_top."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

from dp_top_eval.builder import ROOT, build_dp_top_harness
from dp_top_eval.registry import FORMAT_ORDER, profile_native_k
from dp_top_eval.runner import run_evaluation


DATA_ROOT = ROOT / 'test/testdata_arch'
sys.path.insert(0, str(DATA_ROOT / 'scripts'))
from gen_power_multik_dataset import (CAT_TO_ID, CATEGORIES, FORMAT_REGISTRY, POWER_CASES, SEED,
                                     bf16_u16_to_f32, f32_to_bf16_u16, quantize_real_slice, write_dataset)


DIMENSIONS = (4, 8, 16, 32, 64)
DEFAULT_WORK = ROOT / 'test/runs/dp_top_eval/dimk_20261204'
POOL = DATA_ROOT / 'data/qwen3_8b_raw/qwen3_8b_bf16_k768_pool.npz'
DATASET_NAME = 'dataset_power_multik_v1'


def qwen_slice(a_pool, b_pool, c_pool, k):
    slices = a_pool.shape[1] // k
    blocks = (POWER_CASES + slices - 1) // slices
    a = a_pool[:blocks].reshape(blocks, slices, k)
    b = b_pool[:blocks].reshape(blocks, slices, k)
    dots = np.sum(a.astype(np.float64) * b.astype(np.float64), axis=-1)
    prefix = np.zeros_like(dots)
    prefix[:, 1:] = np.cumsum(dots[:, :-1], axis=1)
    c = (c_pool[:blocks, None].astype(np.float64) + prefix).astype(np.float32)
    return a.reshape(-1, k)[:POWER_CASES], b.reshape(-1, k)[:POWER_CASES], c.ravel()[:POWER_CASES]


def quantize_native(fmt, a, b, groups):
    block = FORMAT_REGISTRY[fmt]['block_size'] or 1
    padding = (-a.shape[1]) % block
    a_pad = np.pad(a, ((0, 0), (0, padding)))
    b_pad = np.pad(b, ((0, 0), (0, padding)))
    a_data, b_data, sa, sb, e1a, e1b, e2a, e2b = quantize_real_slice(fmt, a_pad, b_pad)
    words = groups * 8 // a_data.dtype.itemsize
    if e1a is not None:
        e1_bytes = (groups + 1) // 2
        e2_bytes = (groups + 3) // 4
        e1a, e1b = e1a[:, :e1_bytes], e1b[:, :e1_bytes]
        e2a, e2b = e2a[:, :e2_bytes], e2b[:, :e2_bytes]
    return a_data[:, :words], b_data[:, :words], sa, sb, e1a, e1b, e2a, e2b


def bf16_directed(k):
    groups = k // 4
    rows = groups + 8
    a = np.zeros((rows, k), dtype=np.float32)
    b = np.ones_like(a)
    c = np.full(rows, 3.0, dtype=np.float32)
    cats = np.full(rows, CAT_TO_ID['normals'], dtype=np.uint8)
    for group in range(groups):
        a[group, 4 * group:4 * group + 4] = (1.0, -2.0, 3.0, 4.0)
    a[groups] = np.resize([1.0, -2.0, 3.0, 4.0], k)
    a[groups + 1, ::2] = 16.0
    a[groups + 1, 1::2] = -16.0
    cats[groups + 1] = CAT_TO_ID['cancel']
    a[groups + 2, -1] = 2.0 ** 20
    a[groups + 2, 0] = 1.0
    cats[groups + 2] = CAT_TO_ID['swamping']
    a[groups + 3] = -0.0
    c[groups + 3] = -0.0
    cats[groups + 3] = CAT_TO_ID['zeros']
    a[groups + 4, -1] = np.inf
    a[groups + 5, -1] = -np.inf
    cats[groups + 4:groups + 6] = CAT_TO_ID['infinities']
    a[groups + 6, -1] = np.nan
    cats[groups + 6] = CAT_TO_ID['nans']
    a[groups + 7, -1] = 2.0 ** -133
    c[groups + 7] = 0.0
    cats[groups + 7] = CAT_TO_ID['subnormals']
    return f32_to_bf16_u16(a), f32_to_bf16_u16(b), c, cats


def prepare(work, mpfr):
    dataset = work / DATASET_NAME
    golden = work / 'golden'
    dataset.mkdir(parents=True, exist_ok=False)
    with np.load(POOL) as pool:
        a_pool = bf16_u16_to_f32(pool['A_bf16_u16'])
        b_pool = bf16_u16_to_f32(pool['B_bf16_u16'])
        c_pool = pool['C_fp32'].astype(np.float32)
    manifest = dict(version=DATASET_NAME, plan='dimk_full_mode_qwen3_bf16_directed', seed=SEED,
                    superblock_k=a_pool.shape[1], qwen3_source=str(POOL.relative_to(ROOT)),
                    qwen3_sha256=hashlib.sha256(POOL.read_bytes()).hexdigest(),
                    power_slice=dict(start=0, count=POWER_CASES, category='real_qwen3_8b'),
                    categories=CATEGORIES, datasets={})
    for dim_k in DIMENSIONS:
        groups = dim_k // 4
        for fmt in FORMAT_ORDER:
            native_k = profile_native_k(fmt, groups, 0, 0, 0)
            a, b, c = qwen_slice(a_pool, b_pool, c_pool, native_k)
            a, b, sa, sb, e1a, e1b, e2a, e2b = quantize_native(fmt, a, b, groups)
            cats = np.full(POWER_CASES, CAT_TO_ID['real_qwen3_8b'], dtype=np.uint8)
            if fmt == 'bf16':
                a, b, c, cats = [np.concatenate(pair) for pair in zip((a, b, c, cats), bf16_directed(native_k))]
            if fmt == 'int8':
                c = np.rint(np.clip(c * 64.0, -1e6, 1e6)).astype(np.int32)
            subdir = f'{fmt}/K{native_k}'
            out = dataset / subdir
            files = write_dataset(out, a, b, c, cats, sa, sb, e1a, e1b, e2a, e2b)
            rows = len(c)
            spec = FORMAT_REGISTRY[fmt]
            entry = dict(format=fmt, k=native_k, subdir=subdir, groups=groups, n_cases=rows,
                         power_cases=POWER_CASES, stress_cases=rows - POWER_CASES,
                         payload_bytes=a.nbytes // rows, scale_bytes=sa.nbytes // rows if sa is not None else 0,
                         e1_bytes=e1a.nbytes // rows if e1a is not None else 0,
                         e2_bytes=e2a.nbytes // rows if e2a is not None else 0,
                         storage=spec['storage'], block_size=spec['block_size'], scale_fmt=spec['scale_fmt'],
                         out_dtype=spec['out_dtype'], files=files,
                         category_counts={category: int(np.count_nonzero(cats == index))
                                          for category, index in CAT_TO_ID.items() if np.any(cats == index)})
            manifest['datasets'][f'{fmt}_K{native_k}'] = entry
            (out / 'meta.json').write_text(json.dumps(entry, indent=2) + '\n')
    (dataset / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    subprocess.run([str(mpfr.resolve()), '--data-root', str(dataset), '--golden-root', str(golden)], check=True)


def verify(work, dim_k, verilator, jobs):
    build = build_dp_top_harness(num_base_groups=dim_k // 4, profile_name=f'dimk{dim_k}',
                                 verilator_bin=verilator, jobs=jobs)
    result = run_evaluation(build=build, dataset_dir=work / DATASET_NAME, output_dir=work / f'k{dim_k}',
                            golden_dir=work / 'golden', command=sys.argv)
    checked = result['mpfr_verdict']
    if not (result['all_protocol_pass'] and result['formats_run'] == list(FORMAT_ORDER)
            and checked and checked['all_int_exact'] and checked['all_special_pass']):
        raise ValueError(f'K={dim_k} functional verification failed')
    buckets = checked['formats']['bf16']['buckets']
    if any(buckets[category]['hit_0ulp'] != 1.0
           for category in ('normals', 'subnormals', 'cancel', 'swamping')):
        raise ValueError(f'K={dim_k} differs from MPFR on BF16 directed finite cases')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work-dir', type=Path, default=DEFAULT_WORK)
    commands = parser.add_subparsers(dest='command', required=True)
    preparation = commands.add_parser('prepare')
    preparation.add_argument('--mpfr', type=Path, required=True)
    verification = commands.add_parser('verify')
    verification.add_argument('--k', type=int, choices=DIMENSIONS, required=True)
    verification.add_argument('--verilator')
    verification.add_argument('--jobs', type=int, default=6)
    args = parser.parse_args()
    if args.command == 'prepare':
        prepare(args.work_dir.resolve(), args.mpfr)
    else:
        verify(args.work_dir.resolve(), args.k, args.verilator, args.jobs)


if __name__ == '__main__':
    main()
