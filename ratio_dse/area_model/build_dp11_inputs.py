"""由 1 GHz 硬件实验数据整理 DSE 的两个候选 CSV。

这是准备硬件输入的脚本。日常执行 dse/run.py 会直接读取已有 CSV。
K 扩展直接取整份实测 DP。N 扩展用基线 DP 和独立低精度单元做面积、功耗加和估算。
"""
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB_CSV = (HERE / '../../hw/lab/dp_ratios_1ghz/2026-12-04-v1/data.csv').resolve()
OUT_K = HERE / 'hardware/dp11_k_ext.csv'
OUT_KN = HERE / 'hardware/dp11_kn_ext.csv'

FIELDS = [
    'ratio', 'ext_type', 'top', 'area_um2', 'h_native', 'q_native', 'e_native',
    'bf16_total_mw', 'mxfp8_e4m3_total_mw', 'mxfp4_e2m1_total_mw', 'idle_mw',
    'frequency_hz', 'ii_cycles',
]


def _idle(row):
    """取可用精度中最大的静态功耗，单位 mW。"""
    vals = [
        float(row[k])
        for k in ('bf16_static_mw', 'mxfp8_e4m3_static_mw', 'mxfp4_e2m1_static_mw')
        if row.get(k)
    ]
    return max(vals)


def main():
    with LAB_CSV.open(newline='') as f:
        # 用实验表的 profile 名称定位每种硬件。
        raw = {}
        for row in csv.DictReader(f):
            raw[row['profile']] = row

    base = raw['t8h16q32e64']
    e64 = raw['e64']
    q32 = raw['q32']
    q32e64 = raw['q32e64']

    k_profiles = [
        't8h16q32e64', 't8h16q32e96', 't8h16q32e128', 't8h16q32e192', 't8h16q32e256',
        't8h16q64e64', 't8h16q96e64', 't8h16q128e64',
        't8h16q64e128', 't8h16q96e192', 't8h16q128e256',
    ]

    # 每个实测设计写出一行，列名与 chip.py 的读取接口对应。
    k_rows = []
    for prof in k_profiles:
        row = raw[prof]
        k_rows.append({
            'ratio': row['ratio'],
            'ext_type': 'baseline' if prof == 't8h16q32e64' else 'k_ext',
            'top': row['top'],
            'area_um2': row['area_um2'],
            'h_native': row['h_native'],
            'q_native': row['q_native'],
            'e_native': row['e_native'],
            'bf16_total_mw': row['bf16_total_mw'],
            'mxfp8_e4m3_total_mw': row['mxfp8_e4m3_total_mw'],
            'mxfp4_e2m1_total_mw': row['mxfp4_e2m1_total_mw'],
            'idle_mw': f'{_idle(row):.17g}',
            'frequency_hz': str(int(float(row['frequency_mhz']) * 1_000_000)),
            'ii_cycles': '1',
        })

    # N 扩展计划把独立低精度单元与基线 DP 并排配置。
    def make_n_ext(label, top_name, n_e64=0, n_q32=0, n_qe=0):
        b_idle, e_idle, q_idle, qe_idle = _idle(base), _idle(e64), _idle(q32), _idle(q32e64)
        area = (
            float(base['area_um2'])
            + n_e64 * float(e64['area_um2'])
            + n_q32 * float(q32['area_um2'])
            + n_qe * float(q32e64['area_um2'])
        )
        # 某精度不用的扩展单元只计其静态功耗。
        bf16 = float(base['bf16_total_mw']) + n_e64 * e_idle + n_q32 * q_idle + n_qe * qe_idle
        fp8 = (
            float(base['mxfp8_e4m3_total_mw'])
            + n_e64 * e_idle
            + n_q32 * float(q32['mxfp8_e4m3_total_mw'])
            + n_qe * float(q32e64['mxfp8_e4m3_total_mw'])
        )
        fp4 = (
            float(base['mxfp4_e2m1_total_mw'])
            + n_e64 * float(e64['mxfp4_e2m1_total_mw'])
            + n_q32 * q_idle
            + n_qe * float(q32e64['mxfp4_e2m1_total_mw'])
        )
        idle = b_idle + n_e64 * e_idle + n_q32 * q_idle + n_qe * qe_idle
        return {
            'ratio': label,
            'ext_type': 'n_ext',
            'top': top_name,
            'area_um2': f'{area:.6f}',
            'h_native': '16',
            'q_native': str(32 + 32 * n_q32 + 32 * n_qe),
            'e_native': str(64 + 64 * n_e64 + 64 * n_qe),
            'bf16_total_mw': f'{bf16:.15g}',
            'mxfp8_e4m3_total_mw': f'{fp8:.15g}',
            'mxfp4_e2m1_total_mw': f'{fp4:.15g}',
            'idle_mw': f'{idle:.17g}',
            'frequency_hz': '1000000000',
            'ii_cycles': '1',
        }

    # 对照表给 K/N 扩展加后缀，区分纸面配比相同的两种实现。
    kn_rows = []
    for k_row in k_rows:
        row = dict(k_row)
        if row['ext_type'] == 'k_ext':
            row['ratio'] = row['ratio'] + '_k'
        kn_rows.append(row)

    kn_rows.extend([
        make_n_ext('1:2:8_n', 'dp_top+1x_e64', n_e64=1),
        make_n_ext('1:2:12_n', 'dp_top+2x_e64', n_e64=2),
        make_n_ext('1:2:16_n', 'dp_top+3x_e64', n_e64=3),
        make_n_ext('1:4:4_n', 'dp_top+1x_q32', n_q32=1),
        make_n_ext('1:6:4_n', 'dp_top+2x_q32', n_q32=2),
        make_n_ext('1:8:4_n', 'dp_top+3x_q32', n_q32=3),
        make_n_ext('1:4:8_n', 'dp_top+1x_q32e64', n_qe=1),
        make_n_ext('1:6:12_n', 'dp_top+2x_q32e64', n_qe=2),
        make_n_ext('1:8:16_n', 'dp_top+3x_q32e64', n_qe=3),
    ])

    for path, rows in ((OUT_K, k_rows), (OUT_KN, kn_rows)):
        with path.open('w', newline='') as f:
            w = csv.DictWriter(f, FIELDS, lineterminator='\n')
            w.writeheader()
            w.writerows(rows)
        print(f'Wrote {path.name}: {len(rows)} rows')


if __name__ == '__main__':
    main()
