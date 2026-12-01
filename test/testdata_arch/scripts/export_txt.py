#!/usr/bin/env python3
"""
Export selected test cases from dataset_v1 binary files into human-readable hex .txt
for RTL / CModel single-step debugging.

Example:
  python3 export_txt.py --fmt hif4 --start 0 --count 20 --out /tmp/hif4_debug.txt
"""

import argparse
import json
from pathlib import Path
import numpy as np

BASE_DIR = Path("/home/songxy/workspace/DP-Puzzel/test/testdata_arch")
DATA_ROOT = BASE_DIR / "data/dataset_v1"
GOLDEN_ROOT = BASE_DIR / "golden/dataset_v1"
B200_ROOT = BASE_DIR / "ref_b200/dataset_v1"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fmt", required=True)
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--count", type=int, default=16)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    manifest = json.loads((DATA_ROOT / "manifest.json").read_text())
    info = manifest["formats"][args.fmt]
    cats = manifest["categories"]
    d = DATA_ROOT / args.fmt
    g = GOLDEN_ROOT / args.fmt
    b = B200_ROOT / args.fmt

    K = info["k"]
    st = info["storage"]
    n_cases = info["n_cases"]
    end = min(n_cases, args.start + args.count)

    cat_ids = np.fromfile(d / "category_id.bin", dtype=np.uint8)
    if info["out_dtype"] == "int32":
        C = np.fromfile(d / "c_init.bin", dtype=np.int32)
        G = np.fromfile(g / "golden_int32.bin", dtype=np.int32)
        NV = np.fromfile(b / "b200_out.bin", dtype=np.int32) if (b / "b200_out.bin").exists() else None
    else:
        C = np.fromfile(d / "c_init.bin", dtype=np.uint32)
        G = np.fromfile(g / "golden_rne_fp32.bin", dtype=np.uint32)
        NV = np.fromfile(b / "b200_out.bin", dtype=np.uint32) if (b / "b200_out.bin").exists() else None

    if st == "u32":
        A = np.fromfile(d / "a_data.bin", dtype=np.uint32).reshape(n_cases, K)
        B = np.fromfile(d / "b_data.bin", dtype=np.uint32).reshape(n_cases, K)
        w = 8
    elif st == "u16":
        A = np.fromfile(d / "a_data.bin", dtype=np.uint16).reshape(n_cases, K)
        B = np.fromfile(d / "b_data.bin", dtype=np.uint16).reshape(n_cases, K)
        w = 4
    elif st in ("u8", "u8_high6", "u8_low6", "i8"):
        A = np.fromfile(d / "a_data.bin", dtype=np.uint8).reshape(n_cases, K)
        B = np.fromfile(d / "b_data.bin", dtype=np.uint8).reshape(n_cases, K)
        w = 2
    elif st == "u4x2":
        A = np.fromfile(d / "a_data.bin", dtype=np.uint8).reshape(n_cases, K // 2)
        B = np.fromfile(d / "b_data.bin", dtype=np.uint8).reshape(n_cases, K // 2)
        w = 2

    sa = np.fromfile(d / "a_scale.bin", dtype=np.uint8).reshape(n_cases, -1) if (d / "a_scale.bin").exists() else None
    sb = np.fromfile(d / "b_scale.bin", dtype=np.uint8).reshape(n_cases, -1) if (d / "b_scale.bin").exists() else None
    e1a = np.fromfile(d / "a_e1.bin", dtype=np.uint16) if (d / "a_e1.bin").exists() else None
    e1b = np.fromfile(d / "b_e1.bin", dtype=np.uint16) if (d / "b_e1.bin").exists() else None
    e2a = np.fromfile(d / "a_e2.bin", dtype=np.uint8) if (d / "a_e2.bin").exists() else None
    e2b = np.fromfile(d / "b_e2.bin", dtype=np.uint8) if (d / "b_e2.bin").exists() else None

    lines = [f"# fmt={args.fmt} K={K} storage={st} cases=[{args.start}:{end})"]
    for i in range(args.start, end):
        a_hex = " ".join(f"{int(x):0{w}x}" for x in A[i])
        b_hex = " ".join(f"{int(x):0{w}x}" for x in B[i])
        extra = ""
        if sa is not None:
            extra += " sa=" + ",".join(f"{int(x):02x}" for x in sa[i])
            extra += " sb=" + ",".join(f"{int(x):02x}" for x in sb[i])
        if e1a is not None:
            extra += f" e1a={int(e1a[i]):04x} e1b={int(e1b[i]):04x} e2a={int(e2a[i]):02x} e2b={int(e2b[i]):02x}"
        nv_s = f" b200=0x{int(NV[i]):08x}" if NV is not None else ""
        lines.append(
            f"[{i:6d}] cat={cats[cat_ids[i]]:13s} c=0x{int(C[i]):08x} golden=0x{int(G[i]):08x}{nv_s}{extra}\n"
            f"         A={a_hex}\n"
            f"         B={b_hex}"
        )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(lines) + "\n")
    print(f"[export_txt] Exported {end - args.start} cases to {args.out}")


if __name__ == "__main__":
    main()
