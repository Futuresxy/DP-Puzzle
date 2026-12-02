# 工艺与本机配置

`technologies/` 提供本次 N12 base+LVT TT 0.7 V/85°C profile，不携带库内容或私有路径。实际许可/DB 可读性由环境探测确认，面积与时序状态以对应 run/records 为准。

[25% LVT 工艺配额](technologies/n12-base-lvt25-tt-0p7v-85c.json) 与 [1.30 GHz 约束](../constraints/dp-1300mhz.json) 配对用于本次 dp_top 验收，沿用相同 N12 TT 库与 I/O 预算。 [验收结果](../records/dp_top_v2_0_1_n12_1300mhz_20261202.md)

`machines/machine.example.json` 是无私有信息的填写模板，复制为同目录 `machine.local.json` 后绑定真实 DB、工具和环境入口；local 文件由全仓库 `*.local.*` 规则忽略。许可证在获准环境中提供，不写 JSON。

时序/综合策略在 `../constraints/`，避免与 PVT 或机器位置混合。字段见 [输入契约](../input-contract.md)，全部目录及产物位置见 [路径定义](../paths.md)。
