# 工艺与本机配置

`technologies/` 提供 N12 base+LVT TT 0.7 V/85°C profile。实际许可和 DB 可读性由环境探测确认，面积与时序见 [实验索引](../../lab/README.md)。

论文高频实验使用 [25% LVT 工艺配额](technologies/n12-base-lvt25-tt-0p7v-85c.json) 和相应频率的组合层级展开约束。 [高频 DC 结果](../../lab/dp_high_frequency/2026-12-05-v1/dc_runs.md)

`machines/machine.example.json` 是无私有信息的填写模板，复制为同目录 `machine.local.json` 后绑定真实 DB、工具和环境入口；local 文件由全仓库 `*.local.*` 规则忽略。许可证在获准环境中提供，不写 JSON。

时序/综合策略在 `../constraints/`，避免与 PVT 或机器位置混合。字段见 [输入契约](../input-contract.md)，全部目录及产物位置见 [路径定义](../paths.md)。
