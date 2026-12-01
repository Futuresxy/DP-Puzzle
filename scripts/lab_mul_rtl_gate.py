"""Read-only gate for the lab's clockless multiplier snapshots."""
import hashlib
import json
from pathlib import Path
import re

from rtl_gate import contained, require, rtl_fingerprint


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_mul_export(export_id, root):
    require(re.fullmatch(r"Lab_mul_compare_(dp|tfr)_[0-9a-f]{16}", export_id),
            "Invalid multiplier export ID")
    export = contained(root / "hw/rtl", export_id)
    manifest = json.loads(contained(export, "manifest.json").read_text())
    flavor = export_id.split("_")[3]
    top = "dp_mul_compare_" + flavor
    require(manifest.get("schema") == "dp_mul_compare_v2" and
            manifest.get("status") == "passed" and manifest.get("export_id") == export_id and
            manifest.get("top") == top, "Multiplier snapshot is not passed or has wrong identity")
    require(manifest.get("interface") == dict(clock_port=None, reset_port=None, latency_cycles=0),
            "Expected the clockless multiplier interface")
    language = "systemverilog" if flavor == "tfr" else "verilog"
    defines = ["ASIC"] if flavor == "tfr" else []
    require(manifest.get("source_language") == language and manifest.get("defines") == defines,
            "Multiplier language/ASIC settings changed")
    entries = manifest["files"]
    names = [entry["path"] for entry in entries]
    sources = [entry["path"] for entry in entries if entry["role"] == "source"]
    require(len(set(names)) == len(names) and sources, "Invalid multiplier file manifest")
    require((export / "files.f").read_text().splitlines() == sources, "Multiplier filelist changed")
    require({p.relative_to(export).as_posix() for p in (export / "src").rglob("*") if p.is_file()}
            == set(names), "Missing or extra multiplier RTL")
    for entry in entries:
        frozen = contained(export, entry["path"])
        require(Path(entry["path"]).parts[0] == "src" and entry["role"] in ("source", "header"),
                "Invalid multiplier payload path/role")
        if entry["origin"] == "dp_puzzel":
            require(frozen.read_bytes() == contained(root, entry["source_file"]).read_bytes(),
                    "Current multiplier source differs from snapshot: " + entry["source_file"])
        else:
            require(entry["origin"] == "vortex" and flavor == "tfr", "Unknown RTL origin")
    if flavor == "tfr":
        dependency = json.loads((root / "dependencies/vortex_tfr_arithmetic.json").read_text())
        require(manifest["vortex"] == {k: dependency[k] for k in ("url", "commit", "license")},
                "Vortex pin changed")
        require([e["source_file"] for e in entries if e["origin"] == "vortex"] ==
                dependency["rtl_sources"] + dependency["rtl_headers"], "Vortex source list changed")
    fingerprint = rtl_fingerprint(export)
    require(fingerprint == manifest["rtl_fingerprint"] and export_id.endswith(fingerprint[:16]),
            "Multiplier RTL fingerprint changed")
    receipt_path = contained(root, manifest["verification"])
    require(root / "test/runs/mul_compare" in receipt_path.parents, "Invalid multiplier receipt path")
    receipt = json.loads(receipt_path.read_text())
    require(receipt.get("schema") == "dp_mul_compare_v2" and receipt.get("status") == "passed",
            "Missing passed multiplier simulation")
    vectors = receipt_path.parent / "vectors.txt"
    bench = receipt_path.parent / "dp_mul_compare_tb.v"
    require(sha256(vectors) == receipt["vectors_sha256"] and
            sha256(bench) == receipt["testbench_sha256"] and
            bench.read_bytes() == (root / "lab/mul_compare/dp_mul_compare_tb.v").read_bytes(),
            "Multiplier vectors or testbench changed")
    matches = [result for result in receipt["results"] if result["export_id"] == export_id]
    require(len(matches) == 1, "Ambiguous or missing multiplier result")
    result = matches[0]
    count = sum(receipt["coverage"].values())
    with vectors.open() as stream:
        vector_count = int(stream.readline())
    require(count == 98816 and vector_count == count and
            result["count"] == count and result["status"] == "passed" and result["top"] == top and
            result["rtl_fingerprint"] == fingerprint, "Multiplier coverage/result mismatch")
    require(f"PASS {count} vectors" in contained(root, result["log"]).read_text().splitlines(),
            "Missing real multiplier simulation PASS log")
    return dict(export_id=export_id, top=top, export_dir=str(export), rtl_fingerprint=fingerprint,
                sources=[str(export / name) for name in sources], include_dirs=[str(export / "src")],
                verification_id=receipt_path.parent.name, verification=manifest["verification"],
                source_language=language, defines=defines, checked_vectors=count)
