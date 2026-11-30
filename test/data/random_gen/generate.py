#!/usr/bin/env python3
"""Generate the K16 DP stratified random suite and its two Fraction goldens."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import sys

from suite import CONFIG, FLOAT_QUOTAS, INT_QUOTAS, ROOT, SCHEMA, SEEDS, TEST, format_directory, logical_k
from adapters.cmodel import sha256, write_inputs
from cases.common import make
from reference.architecture import reference
from reference.exact import DTYPES, FORMATS

RNG_DOMAIN = 'dp_stratified_random_v1'
SCALE_FORMATS = {'mxfp4_e2m1': 1, 'nvfp4': 2, 'hif4': 3}
IEEE = {'tf32', 'fp16', 'bf16', 'mxfp8_e5m2'}
E4M3 = 'mxfp8_e4m3'
EXACT_ZERO = (0, 0x80000000)
# Probe below, at, and above the local/global retained-window transition points.
ALIGN_DELTAS = (0, 1, 3, 6, 7, 8, 12, 13, 14, 20, 21, 22, 27, 28, 29, 30,
                31, 32, 37, 38, 39, 40, 64)
TINY32 = (1, 2, 0x003FFFFF, 0x007FFFFE, 0x007FFFFF, 0x00800000, 0x00800001)
SOURCE = 'https://github.com/vortexgpgpu/vortex/tree/d6e0c68bd/hw/unittest/tcu_fedp'


def fp_code(sign, exponent, fraction, exponent_bits, fraction_bits):
    return ((sign << (exponent_bits + fraction_bits)) |
            (exponent << fraction_bits) | fraction)


def normal_max(mode, exponent_bits):
    return (1 << exponent_bits) - (2 if mode in IEEE or mode == 'fp32' else 1)


def normal_code(rng, mode, exponent_bits, fraction_bits, exponent):
    frac_limit = (1 << fraction_bits) - int(mode == E4M3 and exponent == 15)
    return fp_code(rng.getrandbits(1), exponent, rng.randrange(frac_limit),
                   exponent_bits, fraction_bits)


def small_code(rng, exponent_bits, fraction_bits, index):
    max_fraction = (1 << fraction_bits) - 1
    case = index % 3
    fraction = (1, max_fraction)[case] if case < 2 else rng.randint(1, max_fraction)
    return fp_code(rng.getrandbits(1), 0, fraction, exponent_bits, fraction_bits)


def nan_code(rng, mode, exponent_bits, fraction_bits, index):
    if mode == E4M3:
        fraction = 7
    else:
        quiet = 1 << (fraction_bits - 1)
        fraction = (quiet | rng.randrange(quiet)) if index % 2 else rng.randrange(1, quiet)
    return fp_code(rng.getrandbits(1), (1 << exponent_bits) - 1, fraction,
                   exponent_bits, fraction_bits)


def draw_scale(rng, scale_kind, draws):
    # Vortex draws equally from codes near one and the full encoding range.
    # Finite strata reserve the NaN code for explicit injection.
    near = rng.getrandbits(1)
    draws['near_one' if near else 'full_finite'] += 1
    if scale_kind == 1:
        return rng.randint(119, 135) if near else rng.randint(0, 254)
    if scale_kind == 2:
        return rng.randint(0x30, 0x48) if near else rng.randint(0, 0x7E)
    return rng.randint(40 << 2, (56 << 2) | 3) if near else rng.randint(0, 254)


def generate_int(rng, stratum, index, ident, last):
    a = [rng.getrandbits(8) for _ in range(32)]
    b = [rng.getrandbits(8) for _ in range(32)]
    c = rng.getrandbits(32)
    if stratum == 'integer_boundary':
        position = rng.randrange(32)
        a[position] = (0, 128, 127, 255)[index % 4]
        b[position] = (128, 128, 127, 127)[index % 4]
        c = (0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0)[(index // 4) % 4]
        if index % 8 == 1:
            a = [128] + [rng.randrange(128, 256) for _ in range(31)]
            b = [128] + [rng.randrange(128, 256) for _ in range(31)]
            c = 0x7FFFFFFF
        elif index % 8 == 5:
            a = [128] + [rng.randrange(128, 256) for _ in range(31)]
            b = [127] + [rng.randrange(1, 128) for _ in range(31)]
            c = 0x80000000
    return make('int8', a=a, b=b, c=c, ident=ident, last=last)


def align_exponents(rng, a, b, mode, eb, fb, max_exp, center, group_size, index):
    # Select two products in a single group. Split the desired difference across
    # both operands so formats with short exponent fields use the reachable gaps.
    delta = min(ALIGN_DELTAS[index % len(ALIGN_DELTAS)], 2 * (max_exp - 1))
    low_a, low_b = delta // 2, delta - delta // 2
    high_a = max(center, 1 + low_a)
    high_b = max(center, 1 + low_b)
    group = rng.randrange(4) * group_size
    high, low = rng.sample(range(group, group + group_size), 2)
    a[high], b[high] = (normal_code(rng, mode, eb, fb, exp) for exp in (high_a, high_b))
    a[low], b[low] = (normal_code(rng, mode, eb, fb, exp)
                     for exp in (high_a - low_a, high_b - low_b))


def inject_small_output(rng, a, b, mode, eb, fb, bias, scales, index):
    """Exercise final FP32 underflow, including exact half-min-subnormal ties."""
    negative = rng.getrandbits(1)
    target = (-150, -149, -148, -127, -126, -125)[index % 6]
    position = rng.randrange(len(a))
    a[:] = [0] * len(a)
    if mode in ('tf32', 'bf16'):
        exponents = (target // 2, target - target // 2)
        a[position] = fp_code(negative, bias + exponents[0], 0, eb, fb)
        b[position] = fp_code(0, bias + exponents[1], 0, eb, fb)
        return 0
    if mode.startswith('mx'):
        a[position] = fp_code(negative, bias, 0, eb, fb)
        b[position] = fp_code(0, bias, 0, eb, fb)
        for side, exponent in zip(scales, (target // 2, target - target // 2)):
            side[:] = [127 + exponent] * len(side)
        return 0
    # These element/scale ranges cannot reach the FP32 subnormal range with a
    # single nonzero product. Isolate FP32 C to exercise its boundary instead.
    return (negative << 31) | TINY32[index % len(TINY32)]


def generate_float(rng, mode, stratum, index, ident, last, draws):
    datatype = DTYPES[mode]
    _, eb, fb, bias, _, group_size = FORMATS[datatype]
    count = 4 * group_size
    max_exp = normal_max(mode, eb)
    center = max(1, min(max_exp, bias + rng.randint(-3, 3)))
    if mode == 'hif4':
        a, b = ([rng.randrange(1, 8) | (rng.getrandbits(1) << 3)
                 for _ in range(count)] for _ in range(2))
    else:
        a, b = ([normal_code(rng, mode, eb, fb,
                             max(1, min(max_exp, center + rng.randint(-1, 1))))
                 for _ in range(count)] for _ in range(2))
    c = normal_code(rng, 'fp32', 8, 23, 127 + rng.randint(-6, 6))
    kind = SCALE_FORMATS.get(mode, 1 if mode.startswith('mx') else 0)
    grain = 16 if kind == 2 else 64 if kind == 3 else 32
    slots = (count + grain - 1) // grain if kind else 0
    scales = [[draw_scale(rng, kind, draws) for _ in range(slots)] for _ in range(2)]
    metadata = (tuple([rng.getrandbits(1) for _ in range(count // group)]
                      for group in (4, 4, 8, 8)) if mode == 'hif4' else None)

    focus = index % 3
    operands = (a, b)
    position = rng.randrange(count)
    target = a if focus == 0 else b

    if stratum == 'normal_alignment':
        if eb and datatype <= 6:
            align_exponents(rng, a, b, mode, eb, fb, max_exp, center, group_size, index)
        c_exp = 127 + (1 if index % 2 else -1) * ALIGN_DELTAS[index % len(ALIGN_DELTAS)]
        c = normal_code(rng, 'fp32', 8, 23, c_exp)
    elif stratum == 'normal_boundary':
        if focus == 2:
            c = normal_code(rng, 'fp32', 8, 23, (1, 2, 253, 254)[(index // 3) % 4])
        elif eb:
            exponent = (1, min(2, max_exp), max(1, max_exp - 1), max_exp)[(index // 3) % 4]
            fraction = (1 << fb) - 1 - int(mode == E4M3 and exponent == 15)
            target[position] = fp_code(rng.getrandbits(1), exponent, fraction, eb, fb)
        else:
            target[position] = (1, 7, 9, 15)[(index // 3) % 4]
    elif stratum == 'subnormal_ab':
        side = index % 2
        target = operands[side]
        if (index // 2) % 2 == 0:
            target[:] = [0] * count
            positions = (position,)
            c = EXACT_ZERO[rng.getrandbits(1)]
        else:
            positions = range(position % 2, count, 2)
        for slot in positions:
            target[slot] = (small_code(rng, eb, fb, index + slot) if eb else
                            (rng.getrandbits(1) << 3) | (1 + (index + slot) % 2))
    elif stratum == 'subnormal_c':
        c = small_code(rng, 8, 23, index)
        if index % 2 == 0:
            a[:] = [0] * count
    elif stratum == 'subnormal_output':
        c = inject_small_output(rng, a, b, mode, eb, fb, bias, scales, index)
    elif stratum == 'zero':
        zero_sign = 1 << (eb + fb if eb else 3)
        zero = (index % 2) * zero_sign
        if index % 4 < 2:
            a[:] = [zero] * count
            b[:] = [value & (zero_sign - 1) for value in b]
            c = EXACT_ZERO[index % 2]
        elif index % 4 == 2:
            group_start = position // group_size * group_size
            a[group_start:group_start + group_size] = [zero] * group_size
        else:
            for slot in range(position % 2, count, 2):
                a[slot] = (slot % 4 != position % 4) * zero_sign
    elif stratum == 'infinity':
        sign = rng.getrandbits(1)
        if mode not in IEEE or focus == 2:
            c = fp_code(sign, 255, 0, 8, 23)
        else:
            target[position] = fp_code(sign, (1 << eb) - 1, 0, eb, fb)
            other = b if focus == 0 else a
            variant = (index // 3) % 4
            if variant == 0:
                other[position] = (1 << (eb + fb)) * rng.getrandbits(1)
            elif variant == 1:
                product_negative = sign ^ (other[position] >> (eb + fb))
                c = fp_code(1 ^ product_negative, 255, 0, 8, 23)
            elif variant == 2:
                second = (position + group_size) % count
                product_negative = sign ^ (other[position] >> (eb + fb))
                second_sign = 1 ^ product_negative ^ (other[second] >> (eb + fb))
                target[second] = fp_code(second_sign, (1 << eb) - 1, 0, eb, fb)
    elif stratum == 'nan':
        places = ['c']
        if mode in IEEE or mode == E4M3:
            places.extend(['a', 'b'])
        if kind:
            places.extend(['scale_a', 'scale_b'])
        location = places[index % len(places)]
        if location == 'c':
            c = nan_code(rng, 'fp32', 8, 23, index // len(places))
        elif location in ('a', 'b'):
            (a if location == 'a' else b)[position] = nan_code(
                rng, mode, eb, fb, index // len(places))
        else:
            scales[location == 'scale_b'][rng.randrange(slots)] = 0x7F if kind == 2 else 0xFF

    if mode == 'tf32':
        a, b = ([value << 13 for value in values] for values in (a, b))
    return make(mode, a=a, b=b, c=c, sa=scales[0], sb=scales[1],
                ident=ident, last=last, metadata=metadata)


def append_seed(mode, seed, requests, stream):
    quotas = INT_QUOTAS if mode == 'int8' else FLOAT_QUOTAS
    rng = random.Random(f'{RNG_DOMAIN}:{mode}:{seed}')
    count = sum(quotas.values())
    first_id = len(requests)
    draws = dict(near_one=0, full_finite=0)
    for stratum, quota in quotas.items():
        for index in range(quota):
            ident = len(requests)
            last = ident == first_id + count - 1 or rng.randrange(97) == 0
            if mode == 'int8':
                request = generate_int(rng, stratum, index, ident, last)
            else:
                request = generate_float(rng, mode, stratum, index, ident, last, draws)
            requests.append(request)
            limited = reference(request, CONFIG, limited=True)
            exact = reference(request, CONFIG)
            stream.write(json.dumps(dict(
                id=ident, stratum=stratum, d=f'{limited["bits"]:08x}',
                d_datatype=request['c_datatype'], last=int(request['last']),
                exact_fp32_or_int32=f'{exact["bits"]:08x}',
                local_loss=limited['local_loss'], global_loss=limited['global_loss']),
                separators=(',', ':')) + '\n')
    return dict(seed=seed, first_id=first_id, count=count, strata=quotas, scale_draws=draws)


def build_format(job):
    out, mode = job
    relative = format_directory(mode)
    dest = out / relative
    dest.mkdir(parents=True)
    requests = []
    expected_path = dest / 'expected.jsonl'
    with expected_path.open('w') as stream:
        blocks = [append_seed(mode, seed, requests, stream) for seed in SEEDS]
    inputs = dest / 'inputs.txt'
    write_inputs(inputs, requests, CONFIG['k_fp16'])
    manifest = dict(schema=SCHEMA, format=mode, logical_k=logical_k(mode), config=CONFIG,
                    count=len(requests), blocks=blocks,
                    files={p.name: sha256(p) for p in (inputs, expected_path)})
    path = dest / 'manifest.json'
    path.write_text(json.dumps(manifest, indent=2) + '\n')
    return dict(format=mode, path=relative.as_posix(), count=len(requests), sha256=sha256(path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True, help='New dataset directory')
    parser.add_argument('--workers', type=int, default=8)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    jobs = [(args.out, mode) for mode in DTYPES]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        formats = []
        for dataset in pool.map(build_format, jobs):
            formats.append(dataset)
            print(f'{dataset["path"]}: {dataset["count"]}', flush=True)
    sources = [Path(__file__).resolve(), Path(__file__).with_name('suite.py').resolve(),
               TEST / 'cases/common.py', TEST / 'cases/import_legacy.py',
               TEST / 'adapters/cmodel.py', TEST / 'reference/architecture.py', TEST / 'reference/exact.py']
    manifest = dict(schema=SCHEMA, config=CONFIG, tool_python=sys.version,
                    generated_utc=datetime.now(timezone.utc).isoformat(),
                    inspiration=SOURCE, seeds=SEEDS, count=sum(dataset['count'] for dataset in formats),
                    sources={str(path.relative_to(ROOT)): sha256(path) for path in sources},
                    formats=formats)
    path = args.out / 'manifest.json'
    path.write_text(json.dumps(manifest, indent=2) + '\n')
    print(f'{manifest["count"]} vectors: {path}', flush=True)


if __name__ == '__main__':
    main()
