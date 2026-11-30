# 工艺代理归一化

这是论文的解析比较，不是工艺库移植或新EDA测量。用DeepScaleTool的14 nm节点代理12 nm；已为12 nm的数据保持不变。面积效率包含延迟对应的频率缩放，能效按能量缩放；不额外缩放电压。

- `python3 calculate.py`：复算原有Ten-Four四配置比较，保留固定频率的面积缩放敏感性结果。
- `python3.11 normalize_table.py` 从 `table_inputs.json` 和本项目功耗 CSV 计算原始效率及 12 nm 代理值，生成 `table_efficiencies.csv/json` 并更新 `paper/main.tex` 中 `GENERATED DP AREA CELLS` 与 `GENERATED EFFICIENCY ROWS` 注释之间的数值，不再生成独立表格文件。审计 CSV/JSON 记录六种 DP-Puzzle 的 1 GHz 面积和效率。当前中文表在 DP-Puzzle 一列内并列共享基线 1:2:4 与低精度 Q32E64 的面积、Q/E 效率，BF16 只列支持该格式的基线。`DISPLAY_PROFILES` 控制单元格中的展示配置。
- `q32e64_power_source` 指向通过门级 SAIF 审计的[展开版 Q32E64 实测](../../../hw/power/records/q32e64_expanded_20261117.md)，为比较表提供该版本的同网表面积及 MXFP8/MXFP4 功耗。同批的旧 Q32E64 仍见 [latest6_power.csv](../DP_area_power/latest6_power.csv)，用于原六架构对照。
- `dependencies/deepscaletool.json`：官方电子表格固定版本、下载URL、许可与hash。数据源在忽略目录`.deps/`，不提交第三方宏。所用系数已逐项比对原表current/target查表分支，未执行宏。

7→14使用已采用的14→7三位显示系数的倒数；22/28→14使用官方查表比率并保留三位显示精度。效率计算保留输入精度，最后显示三位小数。JSON记录换算因子和输入hash；缺失效率不补零、不从不同统计范围的功耗推断。

详细文献口径和复核记录见`paper/references/notes/dp_comparison.md`。
