#!/usr/bin/env python3
"""Validate an explicit native-K specialization of the shared multi-format DP."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys

import run_verilog as rtl
from adapters.cmodel import evaluate
from adapters.rtl import record_validation, snapshot
from cases.common import make, random_request
from dp_rtl_gate import NATIVE_FORMAT_ROWS, NATIVE_K_PROFILES, frontend_parameters
from reference.architecture import reference
from reference.exact import DTYPES, FORMATS


def format_requests(mode, rng, native_h):
    datatype = DTYPES[mode]
    elements = native_h // 4 * FORMATS[datatype][5]
    unit = int(make(mode, native_h)['a'], 16) & ((1 << FORMATS[datatype][4]) - 1)
    if datatype in (5, 6):
        unit >>= 2  # make() accepts the six-bit encoding, before byte-slot placement.
    # Exercise each input position independently, including the highest group.
    for index in range(elements):
        one_hot = [0] * elements
        one_hot[index] = unit
        yield make(mode, native_h, a=one_hot, ident=index)
    for index in range(elements, NATIVE_FORMAT_ROWS):
        yield random_request(mode, rng, native_h, ident=index)


def expected_rows(requests, config, directory, *, trace=False):
    legal = [request for request in requests if rtl.legal_tuple(request)]
    results = evaluate(legal, trace=trace, config=config, run_dir=directory)
    for request, result in zip(legal, results, strict=True):
        limited = reference(request, config, limited=True)['bits']
        exact = reference(request, config)['bits']
        if int(result['d'], 16) != limited:
            raise AssertionError(f'Independent finite-window mismatch: request {request}, '
                                 f'CModel={result["d"]}, reference={limited:08x}')
        result['exact_fp32_or_int32'] = f'{exact:08x}'
    responses = iter(results)
    return [next(responses) if rtl.legal_tuple(request) else dict(d='00000000')
            for request in requests]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verilator', default=os.environ.get('VERILATOR', 'verilator'))
    parser.add_argument('--profile', required=True, choices=NATIVE_K_PROFILES)
    args = parser.parse_args()
    rtl.VERILATOR = args.verilator
    parameters = frontend_parameters(args.profile)
    native_h, local_w, global_w = (parameters[key] for key in ('K_FP16', 'LOCAL_W', 'GLOBAL_W'))
    scope = (native_h, local_w, global_w)
    config = dict(frontend='multi', k_fp16=native_h, local_shift_mag_width=local_w,
                  global_signed_align_width=global_w)
    seed = 20271105
    rng = random.Random(seed)
    started = datetime.now(timezone.utc)
    rtl.RUN /= started.strftime('%Y%m%dT%H%M%S%fZ')
    rtl.RUN.mkdir(parents=True)
    rtl.EXPORT, rtl.SOURCE_LIST = snapshot('verilog', args.profile)
    executable = rtl.compile_tb(*scope)
    rtl.FRONTEND = args.profile
    scopes = []
    for mode in DTYPES:
        requests = list(format_requests(mode, rng, native_h))
        expected = expected_rows(requests, config, rtl.RUN / mode)
        result = rtl.campaign(mode, *scope, requests, executable, expected=expected)
        result['finite_reference_checked'] = len(expected)
        scopes.append(result)

    requests = [random_request(mode, rng, native_h) for _ in range(52) for mode in DTYPES]
    for mode in ('bf16', 'mxfp8_e4m3', 'mxfp4_e2m1', 'nvfp4', 'hif4'):
        for c in (0, 0x80000000, 1, 0x007fffff, 0x00800000, 0x7f800000,
                  0xff800000, 0x7fc00000):
            requests.append(make(mode, native_h, c=c))
    # Same-sign full-width INT products exercise the positive and negative sums.
    for a in (0x80, 0x7f):
        requests.append(make('int8', native_h, a=[a] * (2 * native_h),
                             b=[0x80] * (2 * native_h), c=0x7fffffff))
    for override in (dict(b_datatype=2), dict(a_datatype=15, b_datatype=15),
                     dict(c_datatype=1), dict(a_scale_datatype=3), dict(b_scale_datatype=1)):
        request = make('fp16', native_h)
        request.update(override)
        requests.append(request)
    for index, request in enumerate(requests):
        request.update(id=index, last=index % 7 == 0)
    expected = expected_rows(requests, config, rtl.RUN / 'mixed-model', trace=True)
    scopes.append(rtl.campaign('mixed-native', *scope, requests, executable,
                               expected=expected, stress=True))
    test_fingerprint = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    record_validation(rtl.EXPORT, scopes, test_fingerprint, phase='all',
                      started=started.isoformat(), run_dir=rtl.RUN,
                      command=[sys.executable, *sys.argv],
                      simulator_version=subprocess.check_output([rtl.VERILATOR, '--version'], text=True).strip(),
                      backend_scope=True)
    summary = rtl.RUN / 'native-k-summary.json'
    summary.write_text(json.dumps(scopes, indent=2) + '\n')
    print(f'EXPORT {rtl.EXPORT.name} RECEIPT {rtl.RUN.name}', flush=True)


if __name__ == '__main__':
    main()
