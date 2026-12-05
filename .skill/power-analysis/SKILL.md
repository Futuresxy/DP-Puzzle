---
name: power-analysis
description: Plan or run single-DP workload power comparisons in DP-Puzzel using VCS native gate-level SAIF and Synopsys Power Compiler. Use for precision-specific activity, annotation audits, and power per MAC.
---

# 单 DP 真实负载功耗

当前入口为 `hw/power/scripts/run_power.py`，命令、固定依赖和机器配置见 [功耗目录](../../hw/power/README.md)。默认工况、数据集与门禁见 [EDA 流程](../../hw/eda-flow.md)。

1. 使用 `--dc-run` 显式选择同源冻结 RTL 与全门禁通过的 DC 结果。检查验证回执、工艺、约束、网表、DDC、SDC 与对应标准单元模型。
2. 按 registry 原生 K 选择 `dataset_power_multik_v1` 中前 1,024 笔 Qwen3-8B 真实负载。合法全模式初始化后逐位比对冻结 RTL 与回执的 `dut_out.bin`。VCS 门级重放核对每拍数值、类型、last、L8 和 II=1，采集稳态 512 周期原生 SAIF。
3. Power Compiler 还原原 DDC 和对应 DB，要求 Nets/Ports/Pins 全量显式注释。审计 SAIF 时长、X/Z、逐引脚活动、电气等价补全和时钟转换时间。
4. 使用 `--lab <实验名>/<版本>` 保存功耗批次。在对应的 `hw/lab` 版本记录 Internal、Switching、Dynamic、Static、Total（mW）与 pJ/MAC，以及工况与 DC、验证 run 关联。工具和商业库配置仅保留在本机。

历史 v1.x 功耗证据见 [归档协议](references/native-saif.md)，现用原始产物见各批次的记录索引。

记录功耗 run 的完成状态及所用 DC run，结果确认后按 [运行产物保留](../../scripts/README.md#运行产物保留) 清理。长期保留须与用户确认具体 run。
