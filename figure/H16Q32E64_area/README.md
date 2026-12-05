# DP 功能面积图

## 当前 `dp_top` · N12 TT / 1.20 GHz

通过版 `dc_dp_top_12041740` 的单张六类环图使用**整单元面积 14,276.65 µm²**，包含组合逻辑、全部流水寄存器和集成时钟门控单元（ICG）。专用结果寄存器按字段计入功能，共用控制、其余转发寄存器和 ICG 计入 Others。 [矢量 PDF](out/dp_top_1200mhz_area_breakdown.pdf) · [S1–S8 的模块和寄存器归属](../../hw/lab/dp_top_area_breakdown/2026-12-04-v1/report.md#s1-s8-如何映射到六类) · [环图数据 CSV](../../hw/lab/dp_top_area_breakdown/2026-12-04-v1/data.csv) · [原始子功能 CSV](../../hw/lab/dp_top_area_breakdown/2026-12-04-v1/breakdown_detail.csv)

默认读取该实验版本的 `data.csv`，使用 `total_um2` 和 `total_percent`。可通过 `--data` 切换同配置、同工况的分类 CSV。在仓库根目录使用带 Matplotlib 的 Python 重绘。

```bash
python3 figure/H16Q32E64_area/plot_dp_top_1200mhz.py
```

14 种配比的整单元绘图数据采用独立的 1.00 GHz 同工况批次。 [1.00 GHz 面积与功耗宽表](../../hw/lab/dp_ratios_1ghz/2026-12-04-v1/data.csv)

[论文图及说明](area_breakdown_paper.md) · [历史六档数据及绘图](history/README.md)
