"""Physical core counts, precision-dependent active cores and exact budget events."""
import csv
from fractions import Fraction
from itertools import pairwise

import numpy as np

MODES = ('BF16', 'MXFP8', 'MXFP4')
K_FIELDS = ('h_native', 'q_native', 'e_native')
POWER_FIELDS = ('bf16_total_mw', 'mxfp8_e4m3_total_mw', 'mxfp4_e2m1_total_mw')
EFF_FIELDS = ('eff_bf16', 'eff_mxfp8', 'eff_mxfp4')


def number(value):
    return Fraction(str(value))


def positive_integer(value):
    n = number(value)
    if n.denominator != 1 or n < 1:
        raise ValueError(f'Expected a positive integer, got {value!r}')
    return int(n)


def resolve_dp_per_core(cfg):
    """Resolve D (DP count per core) from either `dp_per_core` or structured `core` config."""
    if 'core' in cfg:
        core = cfg['core']
        if 'dp_per_core' in core:
            d = positive_integer(core['dp_per_core'])
        else:
            arrays = positive_integer(core['arrays_per_core'])
            m = positive_integer(core['array_m'])
            n = positive_integer(core['array_n'])
            d = arrays * m * n
        if 'dp_per_core' in cfg and positive_integer(cfg['dp_per_core']) != d:
            raise ValueError('Conflicting top-level dp_per_core and core geometry')
        return d
    return positive_integer(cfg['dp_per_core'])


def bin_edges(spec):
    low, high, step = map(number, spec)
    if not 0 < low < high or step <= 0:
        raise ValueError(f'Invalid sweep [start, stop, step]: {spec}')
    count = -((low - high) // step)
    return [low + step * i for i in range(count)] + [high]


class Chip:
    def __init__(self, path, cfg):
        with path.open(newline='') as stream:
            rows = list(csv.DictReader(stream))
        self.ratios = [r['ratio'] for r in rows]
        if len(set(self.ratios)) != len(rows) or cfg['baseline'] not in self.ratios:
            raise ValueError('Hardware needs unique ratio labels and the configured baseline')
        self.base = self.ratios.index(cfg['baseline'])
        self.n0 = positive_integer(cfg['baseline_cores'])
        self.d = resolve_dp_per_core(cfg)
        self.ext_types = [
            row.get('ext_type') or ('baseline' if j == self.base else 'k_ext')
            for j, row in enumerate(rows)
        ]
        self.area = [number(r['area_um2']) for r in rows]
        self.on = [[number(r[f]) for f in POWER_FIELDS] for r in rows]
        self.idle = [number(r['idle_mw']) if r.get('idle_mw') else number(0) for r in rows]
        rates = []
        for j, row in enumerate(rows):
            if self.area[j] <= 0 or not 0 <= self.idle[j] < min(self.on[j]):
                raise ValueError(f'Invalid area or active/idle mW for {self.ratios[j]}')
            f, ii = number(row['frequency_hz']), positive_integer(row['ii_cycles'])
            if f <= 0:
                raise ValueError('frequency_hz must be positive')
            effs = [float(number(row[ef])) if row.get(ef) else 1.0 for ef in EFF_FIELDS]
            if any(not 0 < e <= 1 for e in effs):
                raise ValueError(f'Efficiency must be in (0, 1] for {self.ratios[j]}')
            rates.append([
                float(2 * self.d * f * positive_integer(row[k]) / ii) * eff
                for k, eff in zip(K_FIELDS, effs)
            ])
        self.rate = np.array(rates)
        self.base_max_power = max(self.on[self.base])
        # In mW per DP position: multiply by D/1000 to recover the array budget in W.
        self.reference = self.n0 * self.base_max_power

    def counts(self, alpha, area_scale=Fraction(1)):
        if not 0 < alpha <= 1:
            raise ValueError('alpha must be in (0,1]')
        if area_scale <= 0:
            raise ValueError('area_scale must be positive')
        return [int((area_scale * self.n0) // (1 + alpha * (a / self.area[self.base] - 1))) for a in self.area]

    def active(self, physical, power_scale=Fraction(1), gamma=Fraction(1)):
        if power_scale <= 0:
            raise ValueError('power_scale must be positive')
        if not 0 < gamma <= 1:
            raise ValueError('gamma must be in (0,1]')
        return np.array([[max(0, min(n, int((power_scale * self.n0) // (1 + gamma * (on / self.base_max_power - 1)))))
                          for on in self.on[j]] for j, n in enumerate(physical)], dtype=int)

    def hardware(self, alpha, power_scale=Fraction(1), area_scale=Fraction(1), gamma=Fraction(1)):
        physical = self.counts(alpha, area_scale)
        active = self.active(physical, power_scale, gamma)
        rows = []
        area_budget_mm2 = float(area_scale * self.d * self.n0 * self.area[self.base] / alpha / 10**6)
        core_budget_w = float(power_scale * self.d * self.reference / gamma / 1000)
        for j, ratio in enumerate(self.ratios):
            n = physical[j]
            for p, mode in enumerate(MODES):
                k = int(active[j, p])
                array_used_w = float(self.d * k * self.on[j][p] / 1000)
                core_used_w = float(self.d * k * self.base_max_power * (1 + gamma * (self.on[j][p] / self.base_max_power - 1)) / gamma / 1000)
                rows.append(dict(ratio=ratio, mode=mode, physical=n, active=k,
                                 area_budget_mm2=area_budget_mm2,
                                 dp_area_um2=float(self.area[j]),
                                 dp_active_mw=float(self.on[j][p]),
                                 array_power_w=array_used_w,
                                 core_power_w=core_used_w,
                                 core_power_budget_w=core_budget_w,
                                 tflops=k * self.rate[j, p] / 1e12))
        return rows, physical, active

    def area_events(self, lo, hi, area_scale=Fraction(1)):
        events = {lo, hi}
        lower_counts = self.counts(lo, area_scale)
        upper_counts = self.counts(hi, area_scale)
        for j, area in enumerate(self.area):
            delta = area / self.area[self.base] - 1
            if not delta:
                continue
            bounds = sorted((lower_counts[j], upper_counts[j]))
            for n in range(max(1, bounds[0]), bounds[1] + 2):
                at = (Fraction(area_scale * self.n0, n) - 1) / delta
                if lo < at < hi:
                    events.add(at)
        return sorted(events)

    def gamma_intervals(self, physical, lo, hi, power_scale=Fraction(1)):
        """Yield exact constant-active-core subintervals as gamma varies over [lo, hi]."""
        events = {lo, hi}
        act_lo = self.active(physical, power_scale, lo)
        act_hi = self.active(physical, power_scale, hi)
        for j, n in enumerate(physical):
            for p, on in enumerate(self.on[j]):
                delta = on / self.base_max_power - 1
                if not delta:
                    continue
                k_lo, k_hi = int(act_lo[j, p]), int(act_hi[j, p])
                lo_k, hi_k = sorted((k_lo, k_hi))
                for k in range(max(1, lo_k), min(n, hi_k) + 2):
                    at = (Fraction(power_scale * self.n0, k) - 1) / delta
                    if lo < at < hi:
                        events.add(at)
        for start, stop in pairwise(sorted(events)):
            mid = (start + stop) / 2
            yield start, stop, self.active(physical, power_scale, mid) * self.rate

    def power_intervals(self, physical, lo, hi, gamma=Fraction(1)):
        """Yield exact constant-active-core subintervals as power_scale varies over [lo, hi]."""
        events = {lo, hi}
        act_lo = self.active(physical, lo, gamma)
        act_hi = self.active(physical, hi, gamma)
        for j, n in enumerate(physical):
            for p, on in enumerate(self.on[j]):
                factor = 1 + gamma * (on / self.base_max_power - 1)
                for k in range(int(act_lo[j, p]) + 1, int(act_hi[j, p]) + 1):
                    at = k * factor / self.n0
                    if lo < at < hi:
                        events.add(at)
        for start, stop in pairwise(sorted(events)):
            mid = (start + stop) / 2
            yield start, stop, self.active(physical, mid, gamma) * self.rate


def service_times(work, rates):
    """Return seconds per design. An unavailable mode matters only if demanded."""
    demand = np.asarray(work)
    positive = demand > 0
    if not positive.any():
        raise ValueError('No modeled GEMM work in this workload')
    valid = (rates[:,positive] > 0).all(axis=1)
    times = np.full(len(rates), np.inf)
    times[valid] = (demand[positive] / rates[valid][:,positive]).sum(axis=1)
    return times
