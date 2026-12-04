# 单 DP 真实负载功耗

当前入口 `scripts/run_power.py` 使用通过 v2 门禁的 DC run 和对应的 Verilator 原生 K 回执。每点使用仓库 `dataset_power_multik_v1/<格式>/K<原生K>` 的前 1,024 笔 Qwen3-8B 数据，未参与的物理组输入保持为零。真实负载运行流程见 [EDA 流程](../eda-flow.md) 和 [记录索引](records/README.md)。

## 运行

先按 [固定版本](../../dependencies/petile-power.json) 安装 SAIF 解析和电气别名审计模块。使用本机 `configs/machine.local.json` 绑定 DC、VCS、匹配的标准单元仿真模型和 setup 脚本。Verilator 默认沿用回执中的可执行文件，也可由 `--verilator` 或 machine JSON 指定。工具与工艺库路径仅写入本机配置。

```bash
python3.11 hw/power/scripts/setup_dependency.py --source-repo /path/to/Quant_LLM_Chip_Codesign

# RTL 重放与逐位核对，允许仅 prepare 的 DC run
python3.11 hw/power/scripts/run_power.py --dc-run "hw/dc_syn/runs/$run_id" \
  --formats bf16 --run-id power_base_rtl_check --rtl-only

# 完整功耗测量，使用已完成且通过门禁的 DC run
python3.11 hw/power/scripts/run_power.py --dc-run "hw/dc_syn/runs/$run_id" \
  --machine hw/power/configs/machine.local.json --formats bf16 \
  --run-id power_base_bf16
```

合法全模式初始化结束后，RTL 重放的负载结果逐位对照 `dut_out.bin`。VCS 逐周期核对映射网表输出并采集稳态 512 周期的原生 SAIF，Power Compiler 使用原 DDC 及相应 `.db` 库复核活动和计算功耗。结果记录 Internal、Switching、Dynamic、Static、Total 与 pJ/MAC，适用于综合后零延迟活动、CTS/布线前。

数据集更新后，可用 `--workload-verify-run` 指定新数据的 Verilator 原生 K 回执。功耗流程同时校验 DC 的原回执、网表指纹以及新回执的冻结 RTL、顶层和参数，报告中记录新回执和数据集 manifest 的指纹。

门级冷启动有未初始化数据寄存器时，可以用 `--prime-gate` 在正式回放前送一轮合法全模式零数据并排空流水。随后逐拍核对完整初始化与负载结果，使用同一个稳态 SAIF 窗口。功耗审计记录预热请求数。

每个格式保留 `power_audit.json`、`run.log`、测量报告与压缩 SAIF。有经证明的电气别名补全时，保留原生压缩 SAIF 和补全证据。测量成功后清理编译和回放中间件，失败点保留日志和最小诊断输入。汇总位于批次 `README.md`、`power_summary.json` 和 CSV。诊断模式的 `--allow-timing-fail` 记录 DC 时序状态。

## 历史记录

保留的旧测量可用 [原六架构结果](records/latest_six_retained.md) 和 [功耗批次选择](plans/latest_six_retained.json) 复核。旧 CModel 计划与 Icarus 测量入口可从 [历史 Git 版本](https://github.com/Futuresxy/DP-Puzzel/tree/2b2a9248aa3609549f3171097748a5f85ed83b9d/hw/power) 查看。
