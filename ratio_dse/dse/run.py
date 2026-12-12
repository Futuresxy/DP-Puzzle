"""DSE 入口：读取配置 → 计算芯片有效算力 → 计算模型多精度负载 → 求理论计算时间与加速比。"""

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
# 直接执行 python ratio_dse/dse/run.py 时，让 Python 能找到隔壁的两个建模目录。
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from area_model.chip import Chip, MODES, number, service_times
from compute_model.workload import work_inputs
from evaluate import write_summary

RESULTS_ROOT = ROOT / 'results'


def argument_parser():
    """声明命令行可覆盖的实验参数。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=ROOT / 'configs/canonical_qwen3_32b.json')
    parser.add_argument('--hardware', type=Path, help='覆盖硬件 CSV 路径')
    parser.add_argument('--scenarios', nargs='+', help='覆盖要评估的情景列表')
    parser.add_argument('--alpha', type=str, help='覆盖基线 DP 阵列面积占比 alpha')
    parser.add_argument('--beta', type=str, help='覆盖基线 DP 阵列功耗占比 beta')
    parser.add_argument('--area-scale', dest='area_scale', type=str, help='覆盖总面积预算倍数')
    parser.add_argument('--power-scale', dest='power_scale', type=str, help='覆盖总功耗预算倍数')
    parser.add_argument('--output', type=Path, default=RESULTS_ROOT / 'simple_run')
    return parser


def load_experiment(args):
    """把配置 JSON 读成字典，并解析该实验使用的 4 个输入文件路径。"""
    config = json.loads(args.config.read_text())
    for field in ('scenarios', 'alpha', 'beta', 'area_scale', 'power_scale'):
        value = getattr(args, field)
        if value is not None:
            config[field] = value

    # JSON 里的相对路径以配置文件所在目录为起点。
    paths = {}
    for key in ('hardware', 'model', 'migrations', 'trace'):
        paths[key] = (args.config.parent / config[key]).resolve()
    if args.hardware:
        paths['hardware'] = args.hardware.resolve()
    return config, paths


def stage_weights(config):
    """给各精度情景分配权重（默认等权），用于计算 All 综合行。"""
    scenarios = config['scenarios']
    if 'scenario_weights' not in config:
        return np.full(len(scenarios), 1 / len(scenarios))

    mapping = config['scenario_weights']
    weights = np.array([float(mapping[scenario]) for scenario in scenarios])
    return weights / weights.sum()


def hardware_at_fixed_budget(chip, config):
    """根据面积占比 alpha、功耗占比 beta 及预算倍数，求有效算力表与核数。"""
    alpha = number(config['alpha'])
    beta = number(config.get('beta', config.get('gamma', '1')))
    area_scale = number(config.get('area_scale', '1'))
    power_scale = number(config.get('power_scale', '1'))
    return chip.hardware(alpha, power_scale, area_scale, beta)


def fixed_case(chip, demand, weights, config, hardware=None):
    """用模型负载 ÷ 芯片有效算力，得到各精度情景的计算时间与相对基线的加速比。"""
    if hardware is None:
        hardware = hardware_at_fixed_budget(chip, config)
    hardware_rows, physical_counts, active_counts = hardware

    # 两个数组都是 [配比, 精度]，逐位置相乘得到芯片在各精度的有效算力（FLOP/s）。
    rates = active_counts * chip.rate
    times = np.array([service_times(scenario_work, rates) for scenario_work in demand])

    # 先按情景权重平均时间得到 All 行，拼到最后一行。
    times = np.vstack((times, weights @ times))
    baseline_times = times[:, chip.base]

    scenario_names = [*config['scenarios'], 'All']
    scores = []
    for ratio_index, ratio in enumerate(chip.ratios):
        for scenario_index, scenario in enumerate(scenario_names):
            seconds = times[scenario_index, ratio_index]
            baseline_seconds = baseline_times[scenario_index]
            faster_count = (times[scenario_index] < seconds).sum()
            score = {
                'ratio': ratio,
                'scenario': scenario,
                'mean_seconds': seconds,
                'baseline_seconds': baseline_seconds,
                'speedup': baseline_seconds / seconds,
                'rank': int(1 + faster_count),
                'physical': physical_counts[ratio_index],
            }
            for mode, active_cores in zip(MODES, active_counts[ratio_index]):
                score['active_' + mode] = int(active_cores)
            scores.append(score)
    return hardware_rows, scores


def save(path, rows):
    """将字典列表写成 CSV，第一行字典的键决定列名和顺序。"""
    with path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, rows[0].keys(), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def main():
    # 1. 读取实验配置。
    args = argument_parser().parse_args()
    config, paths = load_experiment(args)

    # 2. 根据硬件 CSV 和面积/功耗预算求可开启核数，得到芯片有效算力。
    chip = Chip(paths['hardware'], config)
    hardware = hardware_at_fixed_budget(chip, config)

    # 3. 统计 Trace 长度桶，展开模型算子并按精度情景累计平均负载（FLOP/请求）。
    demand, tables = work_inputs(config, paths)

    # 4. 负载 ÷ 有效算力，得到理论计算时间和相对基线的加速比。
    weights = stage_weights(config)
    hardware_rows, scores = fixed_case(chip, demand, weights, config, hardware)
    tables['hardware'] = hardware_rows
    tables['fixed_scores'] = scores

    # 5. 保存基础 CSV 结果和 Markdown 汇总报告。
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    for name in ('hardware', 'context_weights', 'weighted_work', 'fixed_scores'):
        save(output / f'{name}.csv', tables[name])
    write_summary(output / 'summary.md', chip, hardware_rows, scores, config)
    print(f"Done! Summary: {output / 'summary.md'}")


if __name__ == '__main__':
    main()
