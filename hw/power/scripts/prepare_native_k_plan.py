#!/usr/bin/env python3
"""Bind same-origin Qwen3-8B prefixes to a full-width multi-format DP."""
import argparse
import json
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / 'scripts'), str(ROOT / 'test')]
from adapters.cmodel import DEFAULT_CONFIG, evaluate, read_inputs, sha256, write_inputs
from adapters.logical import read_logical_inputs
from cases.import_qwen_power import DATASET, audit_results, write_rows
from dp_rtl_gate import frontend_parameters, NATIVE_K_PROFILES
from prepare_expansion_plan import freeze_reference, local_path, make_plan, save
from reference.architecture import reference

DATA_ROOT = ROOT / 'test/data/power'
MODES = {'bf16': 1, 'mxfp8_e4m3': 2, 'mxfp4_e2m1': 4}


def load_input(mode, k):
    source = DATA_ROOT / mode / f'K{k}' / DATASET
    manifest = json.loads((source / 'manifest.json').read_text())
    if manifest['format'] != mode or manifest['logical_k'] != k or manifest['count'] != 1024:
        raise ValueError('Unexpected source dataset identity')
    for name, digest in manifest['files_sha256'].items():
        if sha256(source / name) != digest:
            raise ValueError('Changed source dataset: ' + name)
    requests = (read_inputs(source / 'inputs.txt')[1] if mode == 'bf16'
                else read_logical_inputs(source)[1])
    identity = {'directory': local_path(source), 'manifest_sha256': sha256(source / 'manifest.json')}
    return manifest, requests, identity


def bf16_k32(samples, manifest, baseline):
    # This audited file stores contiguous little-endian [1024,256] BF16
    # activation and weight, and one FP32 C per row. Do not execute its pickle.
    if sha256(samples) != manifest['distribution']['raw_sample_sha256']:
        raise ValueError('Changed Qwen sample archive')
    prefix = 'down_proj_samples/'
    with ZipFile(samples) as archive:
        if archive.read(prefix + 'byteorder') != b'little':
            raise ValueError('Unexpected sample byte order')
        activation, weight, accumulator = (archive.read(prefix + 'data/' + key)
                                           for key in ('0', '2', '4'))
    stride = 256 * 2
    if len(activation) != stride * 1024 or len(weight) != stride * 1024 or len(accumulator) != 4096:
        raise ValueError('Unexpected sample storage dimensions')
    rows = []
    for index, old in enumerate(baseline):
        start = index * stride
        a, b = (int.from_bytes(array[start:start + 64], 'little') for array in (activation, weight))
        c = int.from_bytes(accumulator[index * 4:index * 4 + 4], 'little')
        mask = (1 << 256) - 1
        if (a & mask, b & mask, c) != tuple(int(old[key], 16) for key in ('a', 'b', 'c')):
            raise ValueError(f'Sample identity mismatch at row {index}')
        rows.append(dict(old, a=f'{a:x}', b=f'{b:x}'))
    return rows


def crop(request, native_h):
    widths = {'a': native_h * 16, 'b': native_h * 16,
              'a_scale': native_h * 2, 'b_scale': native_h * 2,
              'a_e1': native_h, 'b_e1': native_h,
              'a_e2': native_h // 2, 'b_e2': native_h // 2}
    return dict(request, **{key: f'{int(request[key], 16) & ((1 << width) - 1):x}'
                            for key, width in widths.items()})


def prepare_datasets(directory, native_h, samples):
    archive = directory / 'reference'
    identity = freeze_reference(ROOT, archive)
    config = dict(DEFAULT_CONFIG, k_fp16=native_h)
    datasets = []
    for mode, factor in MODES.items():
        original, baseline, source = load_input(mode, 16 * factor)
        sources = [source]
        logical_k = native_h * factor
        if native_h == 32 and mode == 'bf16':
            if samples is None:
                raise ValueError('H32 requires --samples pointing to the pinned source archive')
            requests = bf16_k32(samples, original, baseline)
            sources.append({'sample_archive_sha256': sha256(samples)})
        elif native_h == 32:
            wider, requests, source = load_input(mode, logical_k)
            sources.append(source)
            if (wider['distribution']['raw_sample_sha256'] != original['distribution']['raw_sample_sha256']
                    or [crop(row, 16) for row in requests] != [crop(row, 16) for row in baseline]):
                raise ValueError('Wider workload does not match baseline prefixes/scales/C')
        else:
            requests = [crop(row, native_h) for row in baseline]
        target = directory / 'data' / mode
        target.mkdir(parents=True, exist_ok=False)
        write_inputs(target / 'inputs.txt', requests, native_h)
        results = evaluate(requests, config=config, run_dir=target / 'model',
                           binary=archive / 'dp_cmodel_cli')
        rows = []
        for request, result in zip(requests, results, strict=True):
            if (result['id'], result['last'], result['d_datatype']) != (request['id'], request['last'], 0):
                raise ValueError('CModel response identity mismatch')
            if int(result['d'], 16) != reference(request, config, limited=True)['bits']:
                raise ValueError('Native K workload differs from independent finite-window reference')
            bits = reference(request, config)['bits']
            rows.append(dict(result, exact_fp32_or_int32=f'{bits:08x}',
                             cmodel_results={'multi': result['d']}))
        audit = audit_results([int(row['d'], 16) for row in rows],
                              [int(row['exact_fp32_or_int32'], 16) for row in rows])
        if audit['nonfinite_mismatches'] or audit['above_4']:
            raise ValueError(f'{mode} crosses the existing real-workload reference bound: {audit}')
        write_rows(target / 'expected.jsonl', rows)
        record = dict(schema='dp_inputs_v1', format=mode, datatype=original['datatype'],
                      logical_k=logical_k, k_fp16=native_h, count=1024, dataset=DATASET,
                      extraction='native-K prefix at common sample and K start',
                      selected_element_range=[0, logical_k], derived_from=sources,
                      distribution=original['distribution'],
                      c_policy=original['c_policy'], scale_policy=original['scale_policy'],
                      cmodel_config=config, cmodel_sources=identity['sources'],
                      cmodel_binary_sha256=identity['binary_sha256'],
                      cmodel_vs_exact={'multi': audit},
                      files_sha256={name: sha256(target / name)
                                    for name in ('inputs.txt', 'expected.jsonl')})
        save(target / 'manifest.json', record)
        print(f'{mode} K{logical_k}: {audit["count"]} rows, exact={audit["bit_exact"]}, max ULP={audit["max_ulp"]}')
        datasets.append(target)
    return datasets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', choices=('multi', *NATIVE_K_PROFILES), required=True)
    parser.add_argument('--directory', type=Path, required=True)
    parser.add_argument('--samples', type=Path)
    parser.add_argument('--dc-run', type=Path)
    args = parser.parse_args()
    native_h = frontend_parameters(args.profile)['K_FP16']
    local_path(args.directory)
    if args.dc_run is None:
        prepare_datasets(args.directory, native_h, args.samples)
        return
    resolved = json.loads((args.dc_run / 'inputs/resolved.json').read_text())
    if resolved['gate']['frontend'] != args.profile or resolved['gate']['parameters'] != frontend_parameters(args.profile):
        raise ValueError('DC specialization differs from selected power profile')
    datasets = [args.directory / 'data' / mode for mode in MODES]
    for directory, factor in zip(datasets, MODES.values()):
        manifest = json.loads((directory / 'manifest.json').read_text())
        if manifest['logical_k'] != native_h * factor or manifest['k_fp16'] != native_h:
            raise ValueError('Dataset specialization differs from selected power profile')
    plan = make_plan('multi', args.directory / 'reference', datasets, args.dc_run, f'native_h{native_h}')
    output = args.directory / 'plan.json'
    if output.exists() and json.loads(output.read_text()) != plan:
        raise ValueError('Refusing to overwrite a different plan')
    save(output, plan)
    print(output)


if __name__ == '__main__':
    main()
