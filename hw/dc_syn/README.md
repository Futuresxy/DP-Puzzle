# Design Compiler 面积与时序

当前单 DP 流程由 Verilator 原生 K 回归提供验收，DC 对同一冻结快照做映射和质量检查。执行边界与功耗衔接见 [EDA 流程](../eda-flow.md)。论文测量及原始产物见 [实验索引](../lab/README.md)。

## dp_top 在 N12 TT 运行 1.20 GHz

本机工具、setup 脚本和 `.db` 绑定保存在忽略的 `configs/machines/machine.local.json`。Verilator 评测使用 Python 3.11 和支持 C++20 的编译环境。

```bash
receipt=test/runs/dp_top_eval/n12_base_1200
lab=dp_high_frequency/2026-12-05-v2
technology=hw/dc_syn/configs/technologies/n12-base-lvt25-tt-0p7v-85c.json
constraints=hw/dc_syn/constraints/dp-1200mhz-combinational-expand.json
machine=hw/dc_syn/configs/machines/machine.local.json

python3.11 test/run_dp_top_eval.py run --profile t8h16q32e64 --power-multik \
  --local-w 27 --global-w 37 --output-dir "$receipt"
python3.11 hw/dc_syn/scripts/check_environment.py --technology "$technology" --machine "$machine"
export PYTHON=python3.11
bash scripts/dc_syn.sh prepare --verify-run "$receipt" --top-mode dp_top \
  --technology "$technology" --constraints "$constraints" --machine "$machine" --lab "$lab"

# 将 run_id 赋值为 prepare 打印的实际 run ID
bash scripts/dc_syn.sh run --run-id "$run_id"
bash scripts/dc_syn.sh report --run-id "$run_id"
```

`check` 使用和 `prepare` 相同的输入参数，执行只读预检。标准配比按注册表选择顶层，基线展开 `dp_top`，其余配比默认展开各自薄壳。自定义比例使用评测的 `--profile custom` 和四组参数。1 GHz 对比换用 `dp-mixed-1000mhz-incremental.json` 并建立新 run。

## 运行结果与功耗交接

- `inputs/resolved.json` 记录验证回执、冻结文件、工艺、时钟、IO 和选项。运行结束保留已执行的 Tcl、日志、官方报告及 `README.md` / `summary.json`，自动移除 DC 分析缓存。
- `summary.json` 分开记录 `synthesis_valid`、setup/hold、`flow_pass` 与 `power_ready`。退出码 0 表示完整达标，2 表示执行或输入无效，3 表示有效测量有违例，4 表示仍有门禁未能判定。
- `reports/timing_S1.rpt` 至 `timing_S8.rpt` 及 `register_stages.tsv` 用于定位流水级。面积单位为 µm²，时序报告的单位为 ns。工况是 TT、85 °C、0.7 V、综合后 CTS/布线前。
- `netlist/` 中的 mapped Verilog、DDC、SDC 与解析配置由摘要绑定。正式功耗点要求全门禁通过。
- [目录约定](paths.md) · [DC 输入契约](input-contract.md) · [统一运行保留](../../scripts/README.md#运行产物保留)

`--lab <实验名>/YYYY-MM-DD-vN` 选择 `hw/dc_syn/runs/<实验名>/<版本>/` 下的输出。`report --record <文件名>.json` 可将精简证据写入对应的 [实验版本](../lab/README.md)。常用对比表和图表数据在同一版本目录生成。

## 现用分析脚本

| 脚本 | 用途 |
| --- | --- |
| `run_dc.py`、`report_dc.py`、`check_environment.py` | 综合入口、质量检查与 EDA 环境预检 |
| `inspect_dc.py` | 从已保存的 DDC 补查分级时序 |
| `report_dp_dimk.py` | 汇总五档原生 K 的面积、时序和面效 |
| `export_functional_area.py`、`summarize_dp_top_area.py`、`summarize_dp_top_area_views.py` | 从 1.20 GHz dp_top 的映射结果提取并归属叶单元面积，导出整单元和纯组合两种口径 |
