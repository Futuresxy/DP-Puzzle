# 论文 DP 实验数据与原始产物索引

四组实验的 `README.md` 定位原始 DC、功耗与面积分析产物。每组的 `data.csv` 可直接用于绘图。数据绑定下面列出的实验批次。

| 实验与原始产物 | 绘图数据 | 内容 |
| --- | --- | --- |
| [共同 1.00 GHz 的 14 种 DP](dp_ratios_1ghz/README.md) | [CSV](dp_ratios_1ghz/data.csv) | 14 行配比宽表，37 个兼容精度实测功耗点 |
| [基础 dp_top 1.20 GHz 与 Q32E64 1.30 GHz](dp_high_frequency/README.md) | [CSV](dp_high_frequency/data.csv) | 5 行面积、功耗、面效与能效 |
| [基础 dp_top 点积并行度](dp_top_dimk/README.md) | [CSV](dp_top_dimk/data.csv) | 5 行 BF16 K=4/8/16/32/64，含时序状态 |
| [基础 dp_top 内部功能面积](dp_top_area_breakdown/README.md) | [CSV](dp_top_area_breakdown/data.csv) | 6 行功能分类，同网表的整单元与纯组合面积 |

## 清理时的核对依据

四组索引共引用 20 个选用 DC run、12 个修复前序 run 和 16 个功耗批次。共享产物只在其原目录保留一份。

- 各实验列出的选用 DC run 保留映射 Verilog、DDC、SDC、面积、时序报告与输入配置。保留列出的修复前序运行与源 DDC。
- 各实验列出的功耗批次与精度点保留总功耗与层级报告、压缩 SAIF、审计和回放日志。冻结 RTL、验证回执以及负载输入分别由实验文档定位。
- 功能面积实验还依赖 `analysis/functional_20261204T102117561144Z/` 中的逐叶面积和单元归属。DIMK 的 K=64 是论文中的映射点，需连同原始网表、报告与时序诊断保留。

原始大产物在 `hw/dc_syn/runs/`、`hw/power/runs/` 等位置就地引用。清理前可先运行 `python3 scripts/run_retention.py` 预览，并核对其他实验记录引用。 [运行保留规则](../../scripts/README.md) · [DC 记录](../dc_syn/records/README.md) · [功耗记录](../power/records/README.md)
