"""扫描面积占比与功耗参数，统计每个参数区间内的时间和最快配比。"""

from itertools import pairwise
from pathlib import Path
import sys

import numpy as np

_ROOT = str(Path(__file__).resolve().parent.parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from area_model.chip import bin_edges, number, service_times


def _power_regions(chip, demand, physical_counts, power_edges, sweep_gamma, power_scale, fixed_gamma):
    """同一组物理核数下，沿功耗轴分出开启核数和算力都固定的小区间。"""
    power_start = power_edges[0]
    power_stop = power_edges[-1]
    if sweep_gamma:
        intervals = chip.gamma_intervals(physical_counts, power_start, power_stop, power_scale)
    else:
        intervals = chip.power_intervals(physical_counts, power_start, power_stop, fixed_gamma)

    regions = []
    for start, stop, rates in intervals:
        seconds = service_times(demand, rates)
        if not np.isfinite(seconds[chip.base]):
            raise ValueError('Baseline cannot serve the sweep workload at this budget')
        speedups = seconds[chip.base] / seconds

        # isclose 找出并列最快者，并把这段区间的胜出份额均分。
        winners = np.isclose(speedups, speedups.max(), rtol=1e-12, atol=0)
        winner_shares = winners / winners.sum()
        regions.append((start, stop, seconds, speedups, winner_shares))
    return regions


def sweep(chip, demand, config):
    """输入已经按所有选定情景加权的三精度负载，返回四张预算分析表。"""
    sweep_config = config['sweep']
    alpha_edges = bin_edges(sweep_config['alpha'])
    area_scale = number(config.get('area_scale', '1'))
    power_scale = number(config.get('power_scale', config.get('beta', '1')))
    fixed_gamma = number(config.get('gamma', '1'))
    reference_alpha = number(config['alpha'])

    # gamma 轴改变基准阵列功耗占比。兼容旧配置中的 beta 轴，后者改变总功耗预算倍率。
    sweep_gamma = 'gamma' in sweep_config
    power_axis = 'gamma' if sweep_gamma else 'beta'
    power_edges = bin_edges(sweep_config[power_axis])
    if alpha_edges[-1] > 1:
        raise ValueError('Area fractions cannot exceed 1')
    if sweep_gamma and power_edges[-1] > 1:
        raise ValueError('Power fractions (gamma) cannot exceed 1')

    # 配置中的大区间负责输出，实际计算还要在核数跳变的位置精确切开。
    alpha_events = chip.area_events(alpha_edges[0], alpha_edges[-1], area_scale)
    power_bands = list(pairwise(power_edges))
    alpha_scopes = [
        ('map', list(pairwise(alpha_edges))),
        ('reference', [(reference_alpha, reference_alpha)]),
    ]

    power_cache = {}
    cells = []
    bands = []
    reference = []
    domain_time = np.zeros(len(chip.ratios))
    domain_win = np.zeros_like(domain_time)

    for scope, alpha_bands in alpha_scopes:
        for alpha_low, alpha_high in alpha_bands:
            boundaries = [alpha_low]
            for event in alpha_events:
                if alpha_low < event < alpha_high:
                    boundaries.append(event)
            boundaries.append(alpha_high)

            # 这些矩阵的行是功耗轴的大区间，列是候选配比。
            shape = (len(power_bands), len(chip.ratios))
            band_times = np.zeros(shape)
            band_wins = np.zeros(shape)
            min_speedups = np.full(shape, np.inf)
            max_speedups = np.zeros(shape)

            for left, right in pairwise(boundaries):
                # 面积轴小区间在所在大区间中的宽度占比。参考线固定 alpha，所以占比为 1。
                area_weight = 1
                if alpha_high > alpha_low:
                    area_weight = float((right - left) / (alpha_high - alpha_low))
                physical = tuple(chip.counts((left + right) / 2, area_scale))

                # 相同的物理核数得到相同的功耗轴切分，直接复用此前结果。
                if physical not in power_cache:
                    power_cache[physical] = _power_regions(
                        chip, demand, physical, power_edges, sweep_gamma, power_scale, fixed_gamma,
                    )
                for power_left, power_right, seconds, speedups, winner_shares in power_cache[physical]:
                    cell = {
                        'scope': scope,
                        'alpha_lo': float(left),
                        'alpha_hi': float(right),
                        f'{power_axis}_lo': float(power_left),
                        f'{power_axis}_hi': float(power_right),
                    }
                    cell.update(zip(chip.ratios, speedups))
                    cells.append(cell)

                    for band_index, (low, high) in enumerate(power_bands):
                        overlap = min(high, power_right) - max(low, power_left)
                        if overlap <= 0:
                            continue
                        # 二维小区间的面积占比，用来加权时间和胜出份额。
                        weight = area_weight * float(overlap / (high - low))
                        band_times[band_index] += weight * seconds
                        band_wins[band_index] += weight * winner_shares
                        min_speedups[band_index] = np.minimum(min_speedups[band_index], speedups)
                        max_speedups[band_index] = np.maximum(max_speedups[band_index], speedups)

            # 每个大区间内所有候选的胜出份额加起来应等于 1。
            np.testing.assert_allclose(band_wins.sum(axis=1), 1, atol=1e-12, rtol=0)
            for band_index, (low, high) in enumerate(power_bands):
                seconds = band_times[band_index]
                win_shares = band_wins[band_index]
                band_speedups = seconds[chip.base] / seconds
                # 统计在多少参数区间中获胜，以及按平均时间谁更快。
                coverage_winners = np.isclose(win_shares, win_shares.max(), rtol=0, atol=1e-12)
                time_winners = np.isclose(band_speedups, band_speedups.max(), rtol=1e-12, atol=0)
                for ratio_index, ratio in enumerate(chip.ratios):
                    bands.append({
                        'scope': scope,
                        'alpha_lo': float(alpha_low),
                        'alpha_hi': float(alpha_high),
                        f'{power_axis}_lo': float(low),
                        f'{power_axis}_hi': float(high),
                        'ratio': ratio,
                        'win_share': win_shares[ratio_index],
                        'band_speedup': band_speedups[ratio_index],
                        'min_speedup': min_speedups[band_index, ratio_index],
                        'max_speedup': max_speedups[band_index, ratio_index],
                        'coverage_winner': int(coverage_winners[ratio_index]),
                        'mean_time_winner': int(time_winners[ratio_index]),
                    })

                if scope == 'map':
                    domain_size = (alpha_edges[-1] - alpha_edges[0]) * (power_edges[-1] - power_edges[0])
                    weight = float((alpha_high - alpha_low) * (high - low) / domain_size)
                    domain_time += weight * seconds
                    domain_win += weight * win_shares
                else:
                    # 详细表保留所有并列者。参考表按候选 CSV 顺序取第一个。
                    winner = np.flatnonzero(coverage_winners)[0]
                    reference.append({
                        f'{power_axis}_lo': float(low),
                        f'{power_axis}_hi': float(high),
                        'coverage_winner': chip.ratios[winner],
                        'winning_fraction': win_shares[winner],
                        'winner_band_speedup': band_speedups[winner],
                        'winner_min_speedup': min_speedups[band_index, winner],
                        'winner_max_speedup': max_speedups[band_index, winner],
                    })

    domains = []
    for ratio_index, ratio in enumerate(chip.ratios):
        domains.append({
            'ratio': ratio,
            'ratio_of_mean_times': domain_time[chip.base] / domain_time[ratio_index],
            'winning_budget_fraction': domain_win[ratio_index],
        })
    return {
        'budget_bands': bands,
        'reference_bands': reference,
        'domain_scores': domains,
        'budget_cells': cells,
    }
