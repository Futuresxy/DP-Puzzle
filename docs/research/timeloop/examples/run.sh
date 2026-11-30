#!/usr/bin/env bash
set -eu
timeloop_root=${1:?Usage: bash run.sh /path/to/timeloop [output-directory]}
timeloop_root=$(cd "$timeloop_root" && pwd)
case_dir=$(cd "$(dirname "$0")" && pwd)
out=${2:-"$case_dir/results"}
mkdir -p "$out"
out=$(cd "$out" && pwd)
export LD_LIBRARY_PATH="$timeloop_root/lib:$timeloop_root/../.runtime/timeloop/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
sed 's/read_bandwidth: 2.0/read_bandwidth: 1.0/' "$case_dir/gemm.yaml" > "$out/gemm-bw1.yaml"
for bandwidth in bw2 bw1; do
  mkdir -p "$out/$bandwidth"
  input="$case_dir/gemm.yaml"
  if [ "$bandwidth" = bw1 ]; then
    input="$out/gemm-bw1.yaml"
  fi
  (cd "$out/$bandwidth" && "$timeloop_root/bin/timeloop-model" "$input" "$case_dir/prices.yaml" > timeloop.log 2>&1)
done
