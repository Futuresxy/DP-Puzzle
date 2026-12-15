# 实验输入

[operator_dse.json](operator_dse.json) 是当前配置。相对路径从配置文件所在目录解析，命令行提供的相对路径从工作目录解析。切换硬件 CSV 时应同步更新或去掉配置中的 `hardware_source` 来源说明。`--hardware` 覆盖会自动省略默认来源。

- `baseline` 须存在于硬件表中。表中每行参与全部场景。
- `baseline_cores`、`core` 定义基准核数和每核 DP 数量。
- `alpha`、`beta` 分别表示基线阵列占整核的面积和参考功耗比例，范围为 (0, 1]。
- `models`、`recipes` 和 `lengths` 定义负载，长度支持整数或带 K 的字符串。可选 `scenarios` 是精度方案 ID 数组，省略时使用全部方案。

[canonical_qwen3_32b.json](canonical_qwen3_32b.json) 仅为中期材料保留历史引用。旧版按请求权重汇总的运行代码可在 Git 版本 `a700cbd` 查阅。
