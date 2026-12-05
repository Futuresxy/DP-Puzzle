# DP 面积与功耗合图

## 基础 `dp_top` 的 BF16 DIMK 扫描

使用同一版多精度 `dp_top` 比较 BF16 原生 K=4、8、16、32、64。图中分别列出基础组面积、顶层与 C 路径面积、每单位并行度成本，标记 1.00 GHz 的综合验收状态。 [矢量 PDF](dp_top_dimk_n12_1000mhz_20261204.pdf) · [实验与建议](../../hw/dc_syn/records/dp_top_dimk_n12_1000mhz_20261204.md) · [绘图数据 CSV](../../hw/dc_syn/records/dp_top_dimk_n12_1000mhz_20261204.csv)

单幅图用 $K_{\mathrm{BF16}}$ 表示单 DP 每拍并行处理的 BF16 点积项数。同一基础组配置下，MXFP8 的点积并行度为 $K_{\mathrm{MXFP8}} = 2K_{\mathrm{BF16}}$。纵轴按 `2 × K_BF16 × 目标频率（THz）/ 综合单元面积（mm²）` 计算 BF16 峰值面效（TFLOPS/mm²）。橙色标出时序通过点中的最优值，K=64 的空心点表示时序未通过时的目标频率折算值。 [面效折线图 PDF](dp_top_dimk_area_efficiency_20261204.pdf)

```bash
python3.11 figure/DP_area_power/plot_dp_dimk.py
python3.11 figure/DP_area_power/plot_dp_dimk.py --efficiency-only
```

## 当前 14 种配比 · N12 TT / 1.00 GHz

[最新绘图宽表](latest14_area_power_20261204.csv) 每种配比一行，记录原生 H/Q/E 容量、物理组数、标准单元面积，以及 BF16、MXFP8 E4M3、MXFP4 E2M1 的原生 K、动态/静态/总功耗和 pJ/MAC。功耗列的空单元格表示该配比不支持相应精度。`ratio` 是原生 H/Q/E 容量各除以 16，`dc_run_id` 和 `export_id` 对应实际测量。

宽表来自当前已审计的 14 个 DC 结果与 37 个非零 C 功耗点，采用 N12 TT、0.7 V、85 °C、1.00 GHz，开启 ICG。逐精度一行的数据含 SAIF 与报告路径。 [实测总表](../../hw/power/records/latest_14_dp_n12_1000mhz_20261204.md) · [逐点 CSV](../../hw/power/records/latest_14_dp_n12_1000mhz_20261204.csv) · [来源 JSON](../../hw/power/records/latest_14_dp_n12_1000mhz_20261204.json)

```bash
python3.11 figure/DP_area_power/export_latest14.py
```

## 基础 dp_top 1.20 GHz 与独立 Q32E64 1.30 GHz

高频绘图表按每种兼容精度一行记录实测功耗、综合面积、峰值面效（TFLOPS/mm²）和能效（TFLOPS/W）。 [高频绘图 CSV](../../hw/power/records/dp_top_q32e64_n12_high_frequency_power_20261205.csv) · [实验报告](../../hw/power/records/dp_top_q32e64_n12_high_frequency_power_20261205.md)

## 历史对比图

从仓库根目录运行，使用 Python 3、NumPy 和 Matplotlib。

```bash
python3 figure/DP_area_power/plot_latest6_area_power.py --scope nine
```

输出为本目录的 `out/dp_ratio_area_power.pdf`。红色倍率以 `1:2:4` 的综合面积为基准，黑色倍率以该设计的 MXFP8 总功耗为基准，金框标出基准功耗柱。使用 `--output-dir` 可指定其他目录。

| 数据 | 用途 |
| --- | --- |
| [dp11_area_power_fixed_20261116.csv](dp11_area_power_fixed_20261116.csv) | 11 种 DP 的冻结面积（µm²）和分精度总功耗（mW）。合图使用其中 9 种同时支持 BF16、MXFP8 和 MXFP4 的配比。 |
| [dp11_area_power_source_20261112.csv](dp11_area_power_source_20261112.csv) | 逐测量点的来源记录。固定版本、工况、run/export ID 的追溯入口见[原来源清单](dp11_area_power_fixed_20261116.sources.json)。 |
| [q32e64_updated_20261117.csv](q32e64_updated_20261117.csv) | 作者于 11 月 17 日另行给出的优化版 `0:2:4` 整单元数据。面积 9,762.99 µm²，MXFP8、MXFP4 总功耗分别为 12.236951 和 9.189959 mW。两条作者记录均未附 run ID。 |
| `latest6_area.csv`、`latest6_power.csv`、`latest6_sources.json` | 11 月 10 日六种 DP 的测量快照，含 15 个支持的精度点。原脚本的 `--scope six` 与 `--scope ratios` 读取这些数据。`ratio4_costs.csv` 保留四配比的派生结果。 |
| `selected8_area.csv`、`selected8_power.csv`、`sources.json` | 较早的八种设计输入，保留原绘图入口 `plot_area_power.py`。 |

合图数据采用 N12 TT、0.7 V、85 °C、1 GHz。功耗来自 Qwen3-8B 第 0 层 MLP down_proj 输入驱动的门级活动，统计范围为综合后、CTS 与布线前。空白功耗表示该设计不支持相应精度。
