# DP 面积与功耗展示图

## 当前 14 种配比 · N12 TT / 1.00 GHz

[最新绘图宽表](../../hw/lab/dp_ratios_1ghz/2026-12-04-v1/data.csv) 每种配比一行，记录原生 H/Q/E 容量、物理组数、标准单元面积，以及 BF16、MXFP8 E4M3、MXFP4 E2M1 的原生 K、动态/静态/总功耗和 pJ/MAC。功耗列的空单元格表示该配比不支持相应精度。`ratio` 是原生 H/Q/E 容量各除以 16，`dc_run_id` 和 `export_id` 对应实际测量。

宽表来自当前已审计的 14 个 DC 结果与 37 个非零 C 功耗点，采用 N12 TT、0.7 V、85 °C、1.00 GHz，开启 ICG。来源 JSON 保存逐精度的 SAIF 与报告路径。 [实测总表](../../hw/lab/dp_ratios_1ghz/2026-12-04-v1/README.md) · [来源 JSON](../../hw/lab/dp_ratios_1ghz/2026-12-04-v1/data.json)

两个绘图脚本都读取该实验版本的宽表，默认将每张图的矢量 PDF 和 300 dpi PNG 写到 `out/`，两种格式使用相同的文件名主体。柱高使用综合面积（10³ µm²）和总功耗（mW）。柱内的面积倍率以 `1:2:4` 的综合面积为基准，三种精度的功耗倍率共用 `1:2:4` 的 MXFP8 E4M3 总功耗作为基准。功耗基准柱用金框标出。

| 绘图脚本 | 默认输出 |
| --- | --- |
| [plot_latest14_area_power.py](plot_latest14_area_power.py) | 14 档面积图（[PDF](out/dp_area_14_ratios_20261204.pdf)、[PNG](out/dp_area_14_ratios_20261204.png)）和功耗图（[PDF](out/dp_power_14_ratios_20261204.pdf)、[PNG](out/dp_power_14_ratios_20261204.png)）。未支持的精度留空。 |
| [plot_latest11_area_power_combined.py](plot_latest11_area_power_combined.py) | 11 档 `1:x:x` 面积功耗合图（[PDF](out/dp_area_power_11_ratios_20261204.pdf)、[PNG](out/dp_area_power_11_ratios_20261204.png)）。每组并排显示左轴的面积柱和右轴的三种精度功耗柱。 |

从仓库根目录运行，需要 Matplotlib。

```bash
python3 figure/DP_area_power/plot_latest14_area_power.py
python3 figure/DP_area_power/plot_latest11_area_power_combined.py
```

`plot_latest14_area_power.py --output-dir` 可指定输出目录，`plot_latest11_area_power_combined.py --output` 可指定合图两种格式共用的路径和文件名主体。

如需从正式测量 JSON 重新导出当前宽表，可运行 `python3 figure/DP_area_power/export_latest14.py`。 [历史数据及绘图脚本](history/README.md)
