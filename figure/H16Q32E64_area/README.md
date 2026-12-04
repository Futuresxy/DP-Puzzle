# DP 功能面积图

## 当前 `dp_top` · N12 TT / 1.20 GHz

通过版 `dc_dp_top_12041740` 的六类环图并列显示**整单元面积 14,276.65 µm²**和**组合面积 10,925.24 µm²**。整单元图把专用输出寄存器计入产生数据的功能。共用控制、转发寄存器和 ICG 归入 Others。 [矢量 PDF](dp_top_1200mhz_area_breakdown.pdf) · [中文分析](../../hw/dc_syn/records/dp_top_area_breakdown_1200mhz_20261204.md) · [环图数据 CSV](../../hw/dc_syn/records/dp_top_area_breakdown_1200mhz_20261204_views.csv) · [原始子功能 CSV](../../hw/dc_syn/records/dp_top_area_breakdown_1200mhz_20261204_detail.csv)

1.20 GHz 图直接复用 `plot_area.py` 的环图函数、配色和衬线字体，与 `plot_area_comparison.py` 的标题和共用图例风格一致。在仓库根目录使用带 Matplotlib 的 Python 3.11 重绘。

```bash
python3.11 hw/dc_syn/scripts/summarize_dp_top_area_views.py
python3.11 figure/H16Q32E64_area/plot_dp_top_1200mhz.py
```

14 种配比的整单元绘图数据采用独立的 1.00 GHz 同工况批次。 [1.00 GHz 面积与功耗宽表](../DP_area_power/latest14_area_power_20261204.csv)

## 历史六种 DP · 2026-11-10

```bash
python3 figure/H16Q32E64_area/plot_area.py
```

从仓库根目录运行，六张环图输出到本目录的 `out/`。[area.csv](area.csv) 保存 2026-11-10 批次六种 DP 的七类功能面积，共 42 行，单位为 µm²。每张环图以对应设计的七项面积之和为分母。`plot_area_comparison.py` 可另外绘制基线、Q32E64 与 E64 的面积分解对比，三条柱均以基线总面积为分母。

默认输出为 600 dpi PNG，支持 `--dpi` 和 `--figure-dir`。如有新批次的分类报表，原脚本的 `--refresh-from` 可显式导入 `seven_functions_area.csv` 与 `seven_functions_power.csv`，同时更新两份绘图输入。[同批功耗分项](../H16Q32E64_power/power.csv) · [DC 面积记录](../../hw/dc_syn/records/v19_six_dp_20261110.md) · [原始分类与对账](https://github.com/Futuresxy/DP-Puzzel/blob/0582ed58e556e33e13c59bfec8fed787c1f77343/paper/data/H16Q32E64_area/v19_six/README.md)
