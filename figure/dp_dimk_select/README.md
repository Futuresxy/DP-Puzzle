# 基础 DP 的 DIMK 选择

同一版多精度 `dp_top` 在 N12 TT、0.7 V、85 °C、1.00 GHz 目标下比较 BF16 原生 K=4、8、16、32、64。面积图展示基础组面积、顶层与 C 路径面积，以及每单位 BF16 并行度的面积成本。 [绘图 CSV](../../hw/lab/dp_top_dimk/2026-12-04-v1/data.csv) · [综合结果](../../hw/lab/dp_top_dimk/2026-12-04-v1/report.md) · [原始产物与验证索引](../../hw/lab/dp_top_dimk/README.md)

面效图按 `2 × K_BF16 × 目标频率（THz）/ 综合单元面积（mm²）` 计算 BF16 峰值面效。橙色标出通过点中面效最高的 K=16，K=64 的空心点表示时序未通过时按目标频率折算的值。

| 图表 | 矢量 PDF | 300 dpi PNG |
| --- | --- | --- |
| DIMK 面积对比 | [PDF](out/dp_top_dimk_n12_1000mhz_20261204.pdf) | [PNG](out/dp_top_dimk_n12_1000mhz_20261204.png) |
| BF16 峰值面效 | [PDF](out/dp_top_dimk_area_efficiency_20261204.pdf) | [PNG](out/dp_top_dimk_area_efficiency_20261204.png) |

从仓库根目录运行，默认读取实验版本的 CSV 并将两种格式写到本目录的 `out/`。`--output` 可指定两种格式共用的路径和文件名主体。

```bash
python3 figure/dp_dimk_select/plot_dp_dimk.py
python3 figure/dp_dimk_select/plot_dp_dimk.py --efficiency-only
```
