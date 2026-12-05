# 历史六种 DP 的功能面积 · 2026-11-10

本目录的 CSV 保存六种 DP 的七类功能面积，共 42 行，单位为 µm²。单设计环图以对应设计的七项面积之和为分母。三档堆叠图对比基线、Q32E64 和 E64，统一以基线总面积为分母。 [面积 CSV](area.csv) · [同批功耗 CSV](../../H16Q32E64_power/power.csv) · [DC 面积记录](https://github.com/Futuresxy/DP-Puzzel/blob/d5dfd48/hw/dc_syn/records/v19_six_dp_20261110.md) · [原始分类与对账](https://github.com/Futuresxy/DP-Puzzel/blob/0582ed58e556e33e13c59bfec8fed787c1f77343/paper/data/H16Q32E64_area/v19_six/README.md)

从仓库根目录运行，默认生成 600 dpi PNG 并保存到本目录的 `out/`。

```bash
python3 figure/H16Q32E64_area/history/plot_area.py
python3 figure/H16Q32E64_area/history/plot_area_comparison.py
```

如需从分类报表更新输入，可用 `plot_area.py --refresh-from` 导入 `seven_functions_area.csv` 和 `seven_functions_power.csv`。
