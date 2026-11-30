#!/usr/bin/env bash
set -eu
timeloop_root=${1:?Usage: bash run-mapper.sh /path/to/timeloop [output-directory]}
timeloop_root=$(cd "$timeloop_root" && pwd)
case_dir=$(cd "$(dirname "$0")" && pwd)
out=${2:-"$case_dir/results"}
mkdir -p "$out"
out=$(cd "$out" && pwd)
export LD_LIBRARY_PATH="$timeloop_root/lib:$timeloop_root/../.runtime/timeloop/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
mapper=${TIMELOOP_MAPPER:-"$timeloop_root/bin/timeloop-mapper"}
mkdir -p "$out/mapper" "$out/mapper-replay"
(cd "$out/mapper" && "$mapper" "$case_dir/mapper.yaml" "$case_dir/prices.yaml" > mapper.log 2>&1)
awk '/^mapper:/{exit}{print}' "$case_dir/mapper.yaml" > "$out/mapper-replay/problem-arch.yaml"
(cd "$out/mapper-replay" && "$timeloop_root/bin/timeloop-model" problem-arch.yaml "$out/mapper/timeloop-mapper.map.yaml" "$case_dir/prices.yaml" > timeloop.log 2>&1)
diff "$out/mapper/timeloop-mapper.map.txt" "$out/mapper-replay/timeloop-model.map.txt"
for n in 1 2; do
  for m in 1 2; do
    candidate="$out/spatial-${m}x${n}"
    mkdir -p "$candidate"
    tempor_m=$((2/m))
    tempor_n=$((2/n))
    sed -e "s/split: 1, factors: M=2 N=2 K=1/split: 1, factors: M=$m N=$n K=1/" \
        -e "s/target: L1_A, type: temporal, permutation: KMN, factors: M=1 N=1 K=1/target: L1_A, type: temporal, permutation: KMN, factors: M=$tempor_m N=$tempor_n K=1/" \
        "$case_dir/gemm.yaml" > "$candidate/gemm.yaml"
    (cd "$candidate" && "$timeloop_root/bin/timeloop-model" gemm.yaml "$case_dir/prices.yaml" > timeloop.log 2>&1)
  done
done
