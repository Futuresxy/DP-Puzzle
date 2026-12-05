"""Locate DC and power artifacts by experiment version and stable run ID."""

from datetime import date
from pathlib import Path
import re


EXPERIMENT = re.compile(r"[a-z][a-z0-9_]*")
VERSION = re.compile(r"(\d{4}-\d{2}-\d{2})-v[1-9]\d*")


def lab_version(value):
    path = Path(value)
    if (len(path.parts) != 2 or not EXPERIMENT.fullmatch(path.parts[0])
            or not (match := VERSION.fullmatch(path.parts[1]))):
        raise ValueError("Use <experiment>/YYYY-MM-DD-vN")
    date.fromisoformat(match[1])
    return path


def validate_run_path(base, path):
    relative = path.relative_to(base)
    if ".." in relative.parts:
        raise ValueError(f"Run escaped {base}")
    if len(relative.parts) == 3:
        lab_version(relative.parent)
    elif len(relative.parts) != 1:
        raise ValueError(f"Expected a run inside {base}")
    if any(part.is_symlink() for part in (path, *path.parents) if part == base or base in part.parents):
        raise ValueError(f"Symlinked run path rejected: {path}")
    return relative


def list_runs(base):
    if not base.is_dir() or base.is_symlink():
        return []
    result = []
    for entry in base.iterdir():
        if not entry.is_dir() or entry.is_symlink():
            continue
        versions = [p for p in entry.iterdir() if p.is_dir() and not p.is_symlink() and VERSION.fullmatch(p.name)]
        if EXPERIMENT.fullmatch(entry.name) and versions:
            result.extend(run for version in versions for run in version.iterdir()
                          if run.is_dir() and not run.is_symlink())
        else:
            result.append(entry)
    return sorted(result)


def find_run(base, run_id, version=None):
    if not run_id or Path(run_id).name != run_id or run_id in (".", ".."):
        raise ValueError(f"Invalid run ID: {run_id}")
    matches = [path for path in list_runs(base) if path.name == run_id]
    if len(matches) > 1:
        raise ValueError(f"Ambiguous run ID: {run_id}")
    path = base / lab_version(version) / run_id if version else (matches[0] if matches else base / run_id)
    validate_run_path(base, path)
    if matches and path != matches[0]:
        raise ValueError(f"Run ID already belongs to {matches[0]}")
    return path
