# 论文 DP 实验数据与原始产物索引

每组实验按 `YYYY-MM-DD-vN` 保留可发表结果。同一目的的新一轮实验新建版本目录，版本内的 `README.md` 定位原始产物，`data.csv` 用于绘图，机读证据和分析报告随版本保存。 [绘图脚本与输出](../../figure/README.md)

| 实验与原始产物 | 绘图数据 | 内容 |
| --- | --- | --- |
| [共同 1.00 GHz 的 14 种 DP](dp_ratios_1ghz/README.md) | [CSV](dp_ratios_1ghz/2026-12-04-v1/data.csv) | 14 行配比宽表，37 个兼容精度实测功耗点 |
| [基础 dp_top 1.20 GHz 与 Q32E64 1.30 GHz](dp_high_frequency/README.md) | [CSV](dp_high_frequency/2026-12-05-v1/data.csv) | 5 行面积、功耗、面效与能效 |
| [基础 dp_top 点积并行度](dp_top_dimk/README.md) | [CSV](dp_top_dimk/2026-12-04-v1/data.csv) | 5 行 BF16 K=4/8/16/32/64，含时序状态 |
| [基础 dp_top 内部功能面积](dp_top_area_breakdown/README.md) | [CSV](dp_top_area_breakdown/2026-12-04-v1/data.csv) | 1.20 GHz 的六类整单元与纯组合面积 |

## 创建实验版本

用同一个 `--lab <实验名>/YYYY-MM-DD-vN` 运行 DC `prepare` 与 `run_power.py`。原始 DC run 和功耗批次分别写到 `hw/dc_syn/runs/<实验名>/<版本>/` 和 `hw/power/runs/<实验名>/<版本>/`。DC 后续操作按 `--run-id` 查找。功耗用 `--dc-run` 指向源网表所在目录。复用网表时在新版本的索引中注明源 run。

## 清理时的核对依据

四组索引共引用 20 个选用 DC run、12 个修复前序 run 和 16 个功耗批次。共享产物只在其原目录保留一份。

- 各实验列出的选用 DC run 保留映射 Verilog、DDC、SDC、面积、时序报告与输入配置。保留列出的修复前序运行与源 DDC。
- 各实验列出的功耗批次与精度点保留总功耗与层级报告、压缩 SAIF、审计和回放日志。冻结 RTL、验证回执以及负载输入分别由实验文档定位。
- 功能面积实验还依赖 `analysis/functional_20261204T102117561144Z/` 中的逐叶面积和单元归属。DIMK 的 K=64 是论文中的映射点，需连同原始网表、报告与时序诊断保留。

原始大产物从实验版本索引就地查阅。清理前运行 `python3 scripts/run_retention.py` 预览，保留所选结果的引用及复现依赖。 [迁移与清理回执](../dc_syn/maintenance/paper_experiment_layout_20261205.json) · [运行保留规则](../../scripts/README.md) · [DC 用法](../dc_syn/README.md) · [功耗用法](../power/README.md)
