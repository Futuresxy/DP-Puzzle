"""Content-addressed immutable RTL source snapshots for unified dp_top.

Freezes `src/verilog/files.f` and `src/verilog/parameter/*.vh` into
`hw/rtl/DP_verilog_<16-hex-fingerprint>/` with SHA-256 verification so
simulation, DC synthesis, and gate-level power analysis share one exact source.
"""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
from typing import Tuple

ROOT = Path(__file__).resolve().parents[2]

DP_INTERFACE = {
    "clock_port": "clock",
    "reset_port": "rst_n",
    "reset_kind": "synchronous",
    "reset_active": "low",
}


def freeze(
    implementation: str = "verilog",
    frontend: str = "multi",
    *,
    diagnostic: bool = False,
) -> Path:
    """Freeze pure Verilog without producing a simulator-local file list."""
    if implementation != "verilog":
        raise ValueError(f"Only pure-Verilog implementation is maintained (got '{implementation}')")

    base = ROOT / "src/verilog"
    top = "dp_top" if frontend == "multi" else f"dp_top_{frontend}"
    flist_name = "files.f" if frontend == "multi" else f"files_{frontend}.f"
    source_list = base / flist_name
    if not source_list.is_file():
        raise FileNotFoundError(f"RTL filelist not found: {source_list}")

    sources = [
        ROOT / line
        for line in source_list.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("+")
    ]
    sources += sorted((base / "parameter").glob("*.vh"))
    source_hashes = {
        str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sources
    }
    fingerprint = hashlib.sha256(
        json.dumps(source_hashes, sort_keys=True).encode("utf-8")
    ).hexdigest()
    prefix = "DP_verilog_" if frontend == "multi" else f"DP_verilog_{frontend}_"
    export_id = f"{prefix}{fingerprint[:16]}"
    dest = ROOT / "hw/rtl" / export_id

    if not dest.exists():
        dest.mkdir(parents=True)
        exported = {}
        for p in sources:
            rel = p.relative_to(ROOT)
            target = dest / "src" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"// RTL_ID: {export_id}\n" + p.read_text(encoding="utf-8"), encoding="utf-8")
            exported[str(Path("src") / rel)] = hashlib.sha256(target.read_bytes()).hexdigest()

        canonical = ["+incdir+src/src/verilog/parameter"] + [
            str(Path("src") / p.relative_to(ROOT))
            for p in sources
            if p.suffix in (".v", ".sv")
        ]
        (dest / "files.f").write_text("\n".join(canonical) + "\n", encoding="utf-8")
        manifest = {
            "schema_version": 1,
            "export_id": export_id,
            "implementation": implementation,
            "frontend": frontend,
            "source_fingerprint": fingerprint,
            "source_sha256": source_hashes,
            "exported_sha256": exported,
            "status": "generated",
            "verified_scopes": [],
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "top": top,
            "interface": DP_INTERFACE,
            "specialization": "parameterized unified dp_top snapshot; ratio/widths recorded per run",
            "ppa_eligible": False,
        }
        (dest / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        (dest / "README.md").write_text(
            f"# {export_id}\n\n"
            f"Frozen hand-written pure-Verilog RTL snapshot for unified `dp_top` (frontend={frontend}).\n\n"
            f"Created by `test/dp_top_eval/snapshot.py`; no flattening or manual source editing. "
            f"Top: `{top}`. Clock: `clock`. Synchronous reset: `rst_n` (active low).\n",
            encoding="utf-8",
        )

    manifest = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
    if manifest["source_sha256"] != source_hashes:
        raise RuntimeError(f"Snapshot source hash collision in {dest}")
    for rel, digest in manifest["exported_sha256"].items():
        if hashlib.sha256((dest / rel).read_bytes()).hexdigest() != digest:
            raise RuntimeError(f"Modified snapshot file detected: {dest / rel}")

    if not diagnostic:
        manifest.update(status="generated", ppa_eligible=False, interface=DP_INTERFACE)
        (dest / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return dest


def snapshot(
    implementation: str = "verilog",
    frontend: str = "multi",
    *,
    diagnostic: bool = False,
) -> Tuple[Path, Path]:
    """Return the frozen directory and an absolute file list for the simulator."""
    dest = freeze(implementation, frontend, diagnostic=diagnostic)

    # Tool-local absolute filelist under test/runs/dp_top_eval/_build/
    resolved = []
    for line in (dest / "files.f").read_text(encoding="utf-8").splitlines():
        if line.startswith("+incdir+"):
            resolved.append("+incdir+" + str(dest / line[len("+incdir+"):]))
        else:
            resolved.append(str(dest / line))
    build_list = ROOT / "test/runs/dp_top_eval/_build" / f"{dest.name}.f"
    build_list.parent.mkdir(parents=True, exist_ok=True)
    build_list.write_text("\n".join(resolved) + "\n", encoding="utf-8")
    return dest, build_list
