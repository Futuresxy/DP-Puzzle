# 固定面积预算下的九配比核心部署

正文位置：`paper/main.tex` 第四章末节，以及 `paper/dp_puzzle.tex` 对应的硬件面积小节。两份主稿的数值表均直接内联，行数据由 `BEGIN/END FIXED AREA ROWS` 标记，不维护独立表格 TeX。

输入使用 [九配比原始 CSV](../DP_area_power/dp_latest_area_power_20261112.csv)，选择 H16 的九种完整 DP。每种配置的三种模式必须具有一致的综合面积、频率和 II。所有输入保留原始精度，部署核数取整后才对表格显示值舍入。

参数沿用 [原参考场景](../inputs/experiment.json) 的每核 16×16 个 DP、36 个基线核心、基线计算面积占比 0.30、外围面积增量系数 0。频率 1 GHz、II=1 与当前原始记录核对。这里只读取这些硬件参数，不执行该配置中的模型负载搜索。

```bash
# 仅复算 JSON/CSV，并打印可内联的表格行；不绘图，不修改主稿。
python3.11 paper/data/fixed_area/analyze.py
# 只读复核输入、整数面积约束、保存结果及两份主稿的表格值。
python3.11 paper/data/fixed_area/analyze.py --check
```

- [deployment.csv](deployment.csv)：DP 面积、单核面积、整数核心数、剩余预算、H/Q/E 峰值及相对同精度基线的倍数。
- [deployment.json](deployment.json)：相同结果、参数、模型范围及源文件 SHA-256。
- JSON 的 `pareto` 分别记录 H/Q/E 与 Q/E 峰值最大化时的非支配集合和逐候选支配关系。三目标下九种配置均非支配；两目标下为 1:2:12、1:2:16、1:8:16。这里没有引入全芯片功耗预算或工作负载权重。

30% 只标定基线的 DP 计算面积比例。其他候选保持每核外围面积 9.6559663 mm² 不变。核心池共同预算为 496.5925526 mm²；从整芯片面积推导该预算时，固定核外区域先扣除。每个模式的峰值使用充分供数和共享通路独占的条件，三个峰值不能相加为同时算力。

36 核规模可对照华为公开 Ascend 950 白皮书的 950DT 完整规格（PDF 第 13 页）。每核 256 个 DP、1 GHz、30% 面积占比与上述预算是本文分析设定，不是厂商披露的整芯片面积或实现。文献入口见 [本轮审阅记录](../../references/notes/evaluation_condensed_20261116.md)。

这是基于单 DP 综合面积的解析部署估计，未执行新综合、整芯片布局或模型推理实验。旧四配比的核数和三精度峰值已与 `data/results/core_counts_compute_power.csv` 交叉核对；本轮将相同模型扩展至全部九种配比。没有将未知外围功耗视为零，也没有据此输出整芯片功耗或功耗约束下的 Pareto 结论。
