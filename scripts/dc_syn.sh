#!/usr/bin/env bash
set -euo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -z ${PYTHON:-} ]] && command -v python3.11 >/dev/null; then
    PYTHON=python3.11
fi
exec "${PYTHON:-python3}" "$project_root/hw/dc_syn/scripts/run_dc.py" "$@"
