# DP Test & Evaluation Suite

本目录是统一参数化 `dp_top`（v2.0+，`LOCAL_W=27, GLOBAL_W=37`）的标准化验证与统一功耗数据中心。所有历史 v1.x 旧脚本、旧 Verilog TB 与旧文本数据已清理完毕。

## 快速上手

```bash
# 1. 日常原生多 K 功能验收（全部 9 种主配比，自动灌毒 + MPFR 256-bit 评分，~3 秒）
python3 test/run_dp_top_eval.py run --profile all-profiles --power-multik

# 2. 单配比快速验证（如 t8h16q128e256 / t8h16q32e256 / q64 / e64）
python3 test/run_dp_top_eval.py run --profile t8h16q128e256 --power-multik

# 3. 4-group 全量 B200 精度对标（308,500 笔，仅在调整数值位宽/舍入算法时运行）
python3 test/run_dp_top_eval.py run --profile t8h16q32e64 --local-w 27 --global-w 37

# 4. 查看支持格式与配比
python3 test/run_dp_top_eval.py list
```

## 详细文档

- **[测试框架与 Verilator 流程说明](doc/framework.md)**：RTL 快照冻结、Verilator C++ 驱动、协议/灌毒检查、新增配比方法。
- **[标准数据集与 DC / GLS / SAIF 功耗对接说明](doc/datasets-and-power-gls.md)**：`dataset_v1`（B200 定标）与 `dataset_power_multik_v1/<fmt>/K<xx>/`（前 1,024 笔 Qwen3-8B 统一功耗激励 + 后 1,024 笔原生大 K 结构/特殊值测试）的二进制规范及门级仿真 SAIF 对接约定。

## 目录结构

| 路径 | 职责 |
|---|---|
| [run_dp_top_eval.py](run_dp_top_eval.py) | 唯一 CLI 入口（`list` / `run` / `sweep`） |
| [dp_top_eval/](dp_top_eval/) | 自包含 Verilator 评测框架（`snapshot.py` / `builder.py` / `registry.py` / `runner.py` / `metrics.py` / `sweep.py` / `sim/`） |
| [testdata_arch/](testdata_arch/) | 标准 `.bin` 数据集（`dataset_v1` + `dataset_power_multik_v1`）、MPFR 精确参考、B200 参考与生成脚本 |
| [doc/](doc/) | 测试框架与功耗/GLS 对接规范文档 |
| [results/](results/) | 历史与里程碑验证报告留档 |
| `runs/dp_top_eval/` | Verilator 编译缓存与最近一次运行产物 |
