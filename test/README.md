# DP Test & Evaluation Suite

本目录是统一参数化 `dp_top`（v2.0+，`LOCAL_W=27, GLOBAL_W=37`）的标准化验证与统一功耗数据中心。所有历史 v1.x 旧脚本、旧 Verilog TB 与旧文本数据已清理完毕。

## 快速上手

```bash
# 1. 日常原生多 K 功能验收（全部 9 种主配比，自动灌毒 + MPFR Golden 评分，~3 秒）
python3 test/run_dp_top_eval.py run --profile all-profiles --power-multik

# 2. 单配比快速验证（如 t8h16q128e256 / t8h16q32e256 / q32 / e64）
python3 test/run_dp_top_eval.py run --profile t8h16q128e256 --power-multik

# 3. 4-group 全量 B200 精度对标（308,500 笔，仅在调整数值位宽/舍入算法时运行）
python3 test/run_dp_top_eval.py run --profile t8h16q32e64 --local-w 27 --global-w 37

# 4. 查看支持格式与配比
python3 test/run_dp_top_eval.py list
```

## 详细文档

- **[测试框架与 Verilator 流程说明](doc/framework.md)**：RTL 快照冻结、Verilator C++ 驱动、协议/灌毒检查、新增配比方法。
- **[标准数据集与 DC / GLS / SAIF 功耗对接说明](doc/datasets-and-power-gls.md)**：`dataset_v1` B200 定标、`dataset_power_multik_v1/<fmt>/K<xx>/` 二进制规范及门级 SAIF 约定。现用功耗数据为 1,024 笔 Qwen3-8B 非零 C 负载。
- **[独立 Q32 验收](results/dp-top-q32-20261204.md)** 记录四种原生 K32 格式的数值与接口检查。

## 目录结构

| 路径 | 职责 |
|---|---|
| [run_dp_top_eval.py](run_dp_top_eval.py) | 唯一 CLI 入口（`list` / `run` / `sweep`） |
| [dp_top_eval/](dp_top_eval/) | 自包含 Verilator 评测框架（`snapshot.py` / `builder.py` / `registry.py` / `runner.py` / `metrics.py` / `sweep.py` / `sim/`） |
| [testdata_arch/](testdata_arch/) | 标准 `.bin` 数据集（`dataset_v1` + `dataset_power_multik_v1`）、MPFR 精确参考、B200 参考与生成脚本 |
| [doc/](doc/) | 测试框架与功耗/GLS 对接规范文档 |
| [results/](results/) | 正式 Verilator 验证报告留档（按 `<实验目的>_<MMDD>/` 归档） |
| `runs/dp_top_eval/` | Verilator 编译缓存、原始 `dut_out.bin` 与中间日志（按 `<实验目的>_<MMDD>/<profile>/` 存放） |

## 测试规则、输出路径与文件命名约定

1. **中间产物与正式报告分离**：
   - **原始中间文件**（`outputs/<fmt>/dut_out.bin`、仿真日志、`run_meta.json`、`summary.json`）统一存放于 `test/runs/dp_top_eval/<purpose>_<MMDD>/<profile>/`，不作为长期报告入口，可按需清理；
   - **正式 Verilator 报告**（`.md` 汇总表与 `.json` 指标数据）统一归档于 `test/results/<purpose>_<MMDD>/`，长期保留并可追溯至 RTL 快照 `export_id` 与运行参数。
2. **目录与文件命名规则**：
   - **B200 精度对标（`dataset_v1`）**：目录 `test/results/precisionB200_<MMDD>/`，包含总览 `README.md` 与单配比详表 `dp_top_<profile>_vs_b200.{md,json}`；
   - **全配比多 K 功耗与功能验收（`dataset_power_multik_v1`）**：目录 `test/results/power_multik_<MMDD>/`，包含总览 `README.md`、全配比汇总 `summary_all_<N>_profiles.json`，以及各配比独立报告 `dp_top_<profile>.{md,json}`。
3. **必报核心指标与通过规则**：
   - **浮点数值指标**：所有报告必须明确输出 **`BitAcc (Hit@0ULP)`**、**`Hit@1ULP`** 与 **`Hit@4ULP`**（以 [MPFR Golden](testdata_arch/README.md#数学-golden-的重生与验收) 为数学真值）；与 B200 对比时要求全部 6 类数值桶满足 `DUT Hit@1ULP >= B200 - 0.1%` 且 `Hit@4ULP >= B200 - 0.1%`；
   - **整数与特殊值**：INT8/INT32 严格 `mismatch == 0`；多 K 套件中 `±0.0` 要求符号位逐比特精确，`±Inf / qNaN` 100% 通过；
   - **异构隔离验证**：所有异构配比在非满组格式下自动启用 `--poison-inactive`（向非活跃扩展组灌入 `0xFF` 毒值），验证 S6 屏蔽与门控无泄漏。

## 最新正式报告入口（2026-12-02）

- **B200 精度对标（308,500 笔）**：[results/precisionB200_1202/README.md](results/precisionB200_1202/README.md)
- **全部 14 种 DP 配比 `power_multik` 验收**：[results/power_multik_1202/README.md](results/power_multik_1202/README.md)
