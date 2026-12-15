"""从单 DP 的面积、功耗和原生容量，估算预算内的芯片有效算力。

先按面积求物理核数，再按各精度的功耗求可开启核数。
二维表的每一行对应一个候选配比，列按 BF16、MXFP8、MXFP4 排列。
"""

import csv
from fractions import Fraction

import numpy as np

# 这四组名称顺序一致。比如下标 1 都对应 MXFP8。
MODES = ('BF16', 'MXFP8', 'MXFP4')
K_FIELDS = ('h_native', 'q_native', 'e_native')
POWER_FIELDS = ('bf16_total_mw', 'mxfp8_e4m3_total_mw', 'mxfp4_e2m1_total_mw')
EFF_FIELDS = ('eff_bf16', 'eff_mxfp8', 'eff_mxfp4')


def number(value):
    """按输入的十进制文本得到精确分数，用于限核时的取整。"""
    return Fraction(str(value))


def positive_integer(value):
    """检查核数、阵列尺寸等计数参数都是大于零的整数。"""
    parsed = number(value)
    if parsed.denominator != 1 or parsed < 1:
        raise ValueError(f'Expected a positive integer, got {value!r}')
    return int(parsed)


def resolve_dp_per_core(cfg):
    """读取每核 DP 数：阵列数量 × 每个阵列的行数 × 列数。"""
    core = cfg['core']
    if 'dp_per_core' in core:
        return positive_integer(core['dp_per_core'])
    return (
        positive_integer(core['arrays_per_core'])
        * positive_integer(core['array_m'])
        * positive_integer(core['array_n'])
    )


class Chip:
    """读取候选硬件表并保存基线、单元成本和单核算力。"""

    def __init__(self, path, cfg):
        with path.open(newline='') as stream:
            rows = list(csv.DictReader(stream))

        # CSV 顺序决定候选下标，后面的面积、功耗和算力都沿用这个顺序。
        self.ratios = [row['ratio'] for row in rows]
        if len(set(self.ratios)) != len(rows) or cfg['baseline'] not in self.ratios:
            raise ValueError('Hardware needs unique ratio labels and the configured baseline')

        # base 是基线的下标，n0 是基线核数，d 是每核 DP 数。
        self.base = self.ratios.index(cfg['baseline'])
        self.n0 = positive_integer(cfg['baseline_cores'])
        self.d = resolve_dp_per_core(cfg)
        self.ext_types = [
            row.get('ext_type') or ('baseline' if i == self.base else 'k_ext')
            for i, row in enumerate(rows)
        ]

        # area 保存单 DP 面积（µm²），on 保存三档运行功耗（mW/DP）。
        self.area = [number(row['area_um2']) for row in rows]
        self.on = [[number(row[field]) for field in POWER_FIELDS] for row in rows]
        if min(self.area) <= 0 or any(min(powers) <= 0 for powers in self.on):
            raise ValueError('Hardware area and active power must be positive')
        self.ii = [positive_integer(row['ii_cycles']) for row in rows]

        # 计算每种候选在三种精度下的单核算力（FLOP/s）和原生 K 规约维度。
        rates = []
        native_ks = []
        for ratio_index, row in enumerate(rows):
            frequency_hz = number(row['frequency_hz'])
            initiation_interval = self.ii[ratio_index]
            mode_rates = []
            mode_ks = []
            for k_field, eff_field in zip(K_FIELDS, EFF_FIELDS):
                native_k = positive_integer(row[k_field])
                raw_eff = row.get(eff_field)
                efficiency = float(number(raw_eff)) if raw_eff else 1.0
                # 一次乘加计 2 FLOP：2 × 每核 DP 数 × 频率 × 原生 K / II × 效率
                ideal_rate = 2 * self.d * frequency_hz * native_k / initiation_interval
                mode_rates.append(float(ideal_rate) * efficiency)
                mode_ks.append(native_k)
            rates.append(mode_rates)
            native_ks.append(mode_ks)

        # rate[j, p] 是候选 j 在精度 p 下的单核算力（FLOP/s）；native_k[j, p] 是对应原生 K。
        self.rate = np.array(rates)
        self.native_k = np.array(native_ks, dtype=int)
        # 基线最耗电的精度决定功耗预算的参考点。
        self.base_max_power = max(self.on[self.base])
        self.reference = self.n0 * self.base_max_power

    def counts(self, alpha, area_scale=Fraction(1)):
        """按面积预算求每种候选能放下的物理核数。"""
        baseline_area = self.area[self.base]
        budget_in_baseline_cores = area_scale * self.n0
        physical_counts = []
        for dp_area in self.area:
            dp_area_ratio = dp_area / baseline_area
            # 只有占基准核面积 alpha 的 DP 阵列部分随候选变化。
            core_area_ratio = 1 + alpha * (dp_area_ratio - 1)
            # // 向下取整，确保部署的整核总面积在预算内。
            physical_counts.append(int(budget_in_baseline_cores // core_area_ratio))
        return physical_counts

    def active(self, physical, power_scale=Fraction(1), beta=Fraction(1)):
        """逐候选、逐精度求功耗预算内可同时开启的核数（超出功耗墙的核等效为暗硅）。"""
        budget_in_baseline_cores = power_scale * self.n0
        active_counts = []
        for ratio_index, physical_cores in enumerate(physical):
            active_by_mode = []
            for dp_power in self.on[ratio_index]:
                dp_power_ratio = dp_power / self.base_max_power
                # 用阵列功耗占比 beta 折算整核功耗，外围功耗沿用基线。
                core_power_ratio = 1 + beta * (dp_power_ratio - 1)
                power_limited_cores = int(budget_in_baseline_cores // core_power_ratio)
                # 同时满足面积和功耗两个上限，核数下限为零。
                active_by_mode.append(max(0, min(physical_cores, power_limited_cores)))
            active_counts.append(active_by_mode)
        return np.array(active_counts, dtype=int)

    def hardware(self, alpha, power_scale=Fraction(1), area_scale=Fraction(1), beta=Fraction(1)):
        """汇总核数、功耗和有效算力，返回报告行及两组核数。"""
        physical = self.counts(alpha, area_scale)
        active = self.active(physical, power_scale, beta)

        baseline_dp_area = self.area[self.base]
        area_budget_mm2 = float(area_scale * self.d * self.n0 * baseline_dp_area / alpha / 10**6)
        core_budget_w = float(power_scale * self.d * self.reference / beta / 1000)

        rows = []
        for ratio_index, ratio in enumerate(self.ratios):
            physical_cores = physical[ratio_index]
            core_area = self.d * (self.area[ratio_index] + baseline_dp_area * (1 / alpha - 1))
            for mode_index, mode in enumerate(MODES):
                active_cores = int(active[ratio_index, mode_index])
                dp_power = self.on[ratio_index][mode_index]
                native_k = int(self.native_k[ratio_index, mode_index])

                array_used_w = float(self.d * active_cores * dp_power / 1000)
                dp_power_ratio = dp_power / self.base_max_power
                core_power_ratio = 1 + beta * (dp_power_ratio - 1)
                core_used_w = float(self.d * active_cores * self.base_max_power * core_power_ratio / beta / 1000)

                # 开启核数 × 对应精度的单核算力，再转为 TFLOP/s。
                effective_tflops = active_cores * self.rate[ratio_index, mode_index] / 1e12
                rows.append({
                    'ratio': ratio,
                    'mode': mode,
                    'physical': physical_cores,
                    'active': active_cores,
                    'k_native': native_k,
                    'installed_dps': self.d * physical_cores,
                    'peak_mac_per_cycle_per_dp': native_k / self.ii[ratio_index],
                    'area_budget_mm2': area_budget_mm2,
                    'area_used_mm2': float(physical_cores * core_area / 10**6),
                    'dp_area_fraction': float(self.d * self.area[ratio_index] / core_area),
                    'dp_area_um2': float(self.area[ratio_index]),
                    'dp_active_mw': float(dp_power),
                    'array_power_w': array_used_w,
                    'core_power_w': core_used_w,
                    'core_power_budget_w': core_budget_w,
                    'tflops': effective_tflops,
                })
        return rows, physical, active
