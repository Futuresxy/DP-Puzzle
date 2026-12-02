"""RTL snapshot freezing and cached Verilator C++ harness compilation for dp_top."""
from dataclasses import dataclass
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from typing import Optional

ROOT = Path(__file__).resolve().parents[2]
SIM_SRC_DIR = Path(__file__).resolve().parent / "sim"
BUILD_CACHE_ROOT = ROOT / "test/runs/dp_top_eval/_build"
LINT_CONFIG = SIM_SRC_DIR / "dp_top.vlt"

from .snapshot import snapshot


@dataclass(frozen=True)
class BuildArtifact:
    exe_path: Path
    export_id: str
    export_dir: Path
    build_dir: Path
    verilator_bin: str
    verilator_version: str
    k_fp16: int
    local_w: int
    global_w: int
    lint_log: Path
    compile_log: Path
    rebuilt: bool
    num_base_groups: int = 4
    num_qe_groups: int = 0
    num_q_groups: int = 0
    num_e_groups: int = 0
    enable_int8: int = 1
    profile_name: str = "t8h16q32e64"


def find_verilator(explicit: Optional[str] = None) -> str:
    """Locate verilator binary: explicit > PATH > /opt/verilator > /eda/verilator."""
    if explicit:
        p = Path(explicit)
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
        resolved = shutil.which(explicit)
        if resolved:
            return resolved
        raise FileNotFoundError(f"Specified verilator binary not executable: {explicit}")

    in_path = shutil.which("verilator")
    if in_path and re.match(r"Verilator (?:[5-9]|\d{2,})\.", get_verilator_version(in_path)):
        return in_path

    candidates = []
    for base in (Path("/opt/verilator"), Path("/eda/verilator")):
        if base.is_dir():
            for bin_path in base.glob("*/bin/verilator"):
                if bin_path.is_file() and os.access(bin_path, os.X_OK):
                    candidates.append(bin_path)
    if candidates:
        # Prefer newest version directory name (e.g. v5.050 over v4.228)
        candidates.sort(key=lambda p: p.parent.parent.name, reverse=True)
        return str(candidates[0])

    raise FileNotFoundError(
        "Could not locate Verilator 5 or newer in PATH, /opt/verilator, or /eda/verilator. "
        "Pass --verilator /path/to/verilator."
    )


def get_verilator_version(verilator_bin: str) -> str:
    proc = subprocess.run([verilator_bin, "--version"], text=True, capture_output=True, check=True)
    return proc.stdout.strip().splitlines()[0]


def _harness_fingerprint() -> str:
    h = hashlib.sha256()
    for name in ("dp_top_packer.hpp", "dp_top_eval_main.cpp", LINT_CONFIG.name):
        p = SIM_SRC_DIR / name
        h.update(name.encode("utf-8"))
        h.update(p.read_bytes())
    return h.hexdigest()[:16]


def _run_logged(cmd, log_path: Path) -> str:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True)
    log_path.write_text(proc.stdout + proc.stderr, encoding="utf-8")
    if proc.returncode != 0:
        tail = (proc.stdout + proc.stderr)[-4000:]
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}\nSee {log_path}\n{tail}")
    return proc.stdout


def build_dp_top_harness(
    *,
    k_fp16: int = 16,
    local_w: int = 27,
    global_w: int = 37,
    num_base_groups: int = 4,
    num_qe_groups: int = 0,
    num_q_groups: int = 0,
    num_e_groups: int = 0,
    enable_int8: Optional[int] = None,
    profile_name: str = "t8h16q32e64",
    verilator_bin: Optional[str] = None,
    jobs: int = 4,
    rebuild: bool = False,
) -> BuildArtifact:
    """Freeze unified dp_top RTL snapshot and build (or reuse cached) Verilator C++ harness."""
    total_groups = num_base_groups + num_qe_groups + num_q_groups + num_e_groups
    hif4_groups = num_base_groups + num_qe_groups + num_e_groups
    eff_enable_int8 = (1 if num_base_groups > 0 else 0) if enable_int8 is None else int(enable_int8)
    if total_groups < 1 or total_groups > 16:
        raise ValueError(f"TOTAL_GROUPS must be in 1..16 (got {total_groups})")

    vbin = find_verilator(verilator_bin)
    vver = get_verilator_version(vbin)

    # diagnostic=True preserves existing ppa_eligible/status on already-validated snapshots
    export_dir, source_list = snapshot("verilog", "multi", diagnostic=True)
    export_id = export_dir.name
    harness_fp = _harness_fingerprint()

    ratio_tag = f"b{num_base_groups}_qe{num_qe_groups}_q{num_q_groups}_e{num_e_groups}_i{eff_enable_int8}"
    build_dir = BUILD_CACHE_ROOT / f"{export_id}_{ratio_tag}_l{local_w}_g{global_w}_{harness_fp}"
    obj_dir = build_dir / "obj_dir"
    exe_path = obj_dir / "Vdp_top_eval"
    lint_log = build_dir / "lint.log"
    compile_log = build_dir / "compile.log"
    meta_path = build_dir / "build_meta.json"

    if not rebuild and exe_path.is_file() and meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if (
            meta.get("export_id") == export_id
            and meta.get("harness_fingerprint") == harness_fp
            and meta.get("verilator_version") == vver
            and meta.get("ratio_tag") == ratio_tag
        ):
            return BuildArtifact(
                exe_path=exe_path,
                export_id=export_id,
                export_dir=export_dir,
                build_dir=build_dir,
                verilator_bin=vbin,
                verilator_version=vver,
                k_fp16=k_fp16,
                local_w=local_w,
                global_w=global_w,
                lint_log=lint_log,
                compile_log=compile_log,
                rebuilt=False,
                num_base_groups=num_base_groups,
                num_qe_groups=num_qe_groups,
                num_q_groups=num_q_groups,
                num_e_groups=num_e_groups,
                enable_int8=eff_enable_int8,
                profile_name=profile_name,
            )

    build_dir.mkdir(parents=True, exist_ok=True)
    lint_flags = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-VARHIDDEN"]
    param_flags = [
        f"-GNUM_BASE_GROUPS={num_base_groups}",
        f"-GNUM_QE_GROUPS={num_qe_groups}",
        f"-GNUM_Q_GROUPS={num_q_groups}",
        f"-GNUM_E_GROUPS={num_e_groups}",
        f"-GENABLE_INT8={eff_enable_int8}",
        f"-GLOCAL_W={local_w}",
        f"-GGLOBAL_W={global_w}",
    ]

    # 1. Lint frozen dp_top RTL
    _run_logged(
        [
            vbin,
            "--lint-only",
            *lint_flags,
            "--language", "1364-2005",
            "--top-module", "dp_top",
            str(LINT_CONFIG),
            "-f", str(source_list),
            *param_flags,
        ],
        lint_log,
    )

    # 2. Build native Verilator C++ executable (Vdp_top + dp_top_eval_main.cpp)
    cflags = (
        f"-O3 -std=c++20 -I{SIM_SRC_DIR} "
        f"-DDP_TOTAL_GROUPS={total_groups} -DDP_HIF4_GROUPS={hif4_groups}"
    )
    with TemporaryDirectory(prefix="compile_", dir=build_dir) as scratch:
        _run_logged(
            [
                vbin,
                "--cc",
                "--exe",
                "--build",
                "-j", str(jobs),
                "--language", "1364-2005",
                "-Wno-WIDTH",
                "-Wno-UNUSEDSIGNAL",
                "-Wno-UNUSEDPARAM",
                "--top-module", "dp_top",
                str(LINT_CONFIG),
                "--prefix", "Vdp_top",
                "-o", "Vdp_top_eval",
                "--Mdir", scratch,
                *param_flags,
                "-CFLAGS", cflags,
                "-f", str(source_list),
                str(SIM_SRC_DIR / "dp_top_eval_main.cpp"),
            ],
            compile_log,
        )
        obj_dir.mkdir(exist_ok=True)
        (Path(scratch) / exe_path.name).replace(exe_path)

    meta_path.write_text(
        json.dumps(
            {
                "export_id": export_id,
                "harness_fingerprint": harness_fp,
                "verilator_bin": vbin,
                "verilator_version": vver,
                "ratio_tag": ratio_tag,
                "profile_name": profile_name,
                "num_base_groups": num_base_groups,
                "num_qe_groups": num_qe_groups,
                "num_q_groups": num_q_groups,
                "num_e_groups": num_e_groups,
                "enable_int8": eff_enable_int8,
                "local_w": local_w,
                "global_w": global_w,
            },
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    return BuildArtifact(
        exe_path=exe_path,
        export_id=export_id,
        export_dir=export_dir,
        build_dir=build_dir,
        verilator_bin=vbin,
        verilator_version=vver,
        k_fp16=k_fp16,
        local_w=local_w,
        global_w=global_w,
        lint_log=lint_log,
        compile_log=compile_log,
        rebuilt=True,
        num_base_groups=num_base_groups,
        num_qe_groups=num_qe_groups,
        num_q_groups=num_q_groups,
        num_e_groups=num_e_groups,
        enable_int8=eff_enable_int8,
        profile_name=profile_name,
    )
