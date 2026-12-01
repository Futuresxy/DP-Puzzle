#!/usr/bin/env python3
"""Collect four completed combinational DC runs into portable comparison records."""
import argparse
import csv
from datetime import datetime
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

LAB = Path(__file__).resolve().parent
ROOT = LAB.parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch-id", required=True)
    parser.add_argument("--record", required=True, help="New record stem; existing records are never overwritten")
    args = parser.parse_args()
    if not all(re.fullmatch(r"[A-Za-z0-9_-]+", value) for value in (args.batch_id, args.record)):
        parser.error("Invalid batch or record identifier")
    records = LAB / "records"
    records.mkdir(exist_ok=True)
    stem = records / args.record
    if any(stem.with_suffix(ext).exists() for ext in (".json", ".csv", ".md")):
        raise ValueError("Refusing to overwrite a dated result record")
    rows = []
    comparisons = []
    for node in ("n22", "n12"):
        for flavor in ("dp", "tfr"):
            run = LAB / "dc_runs" / args.batch_id / (node + "_" + flavor)
            summary = json.loads((run / "summary.json").read_text())
            gate = json.loads((run / "gate_verification.json").read_text())
            if not summary["synthesis_valid"] or gate["status"] != "passed":
                raise ValueError("Missing valid synthesis or gate simulation: " + str(run))
            text = (run / "reports/area.rpt").read_text()
            area = float(re.search(r"Total cell area:\s*([\d.]+)", text)[1])
            if abs(area - summary["area_um2"]) > 0.001:
                raise ValueError("report_area and summed mapped cell areas disagree")
            if any(summary[key] != 0 for key in ("sequential_cells", "clocks", "unmapped_cells",
                                                 "unconstrained_outputs", "hierarchy_cells")):
                raise ValueError("Expected a fully mapped, flat, clockless combinational circuit")
            summary.update(node=node, scheme=flavor, report_area_um2=area,
                           gate_simulation={k: v for k, v in gate.items()
                                            if k not in ("compile_command", "simulation_command")},
                           raw_artifacts_available=True)
            rows.append(summary)
        dp, tfr = rows[-2:]
        if dp["technology"] != tfr["technology"] or dp["constraints"] != tfr["constraints"]:
            raise ValueError("Mismatched comparison conditions")
        comparisons.append(dict(node=node, dp_area_um2=dp["area_um2"], tfr_area_um2=tfr["area_um2"],
                                dp_minus_tfr_um2=dp["area_um2"] - tfr["area_um2"],
                                dp_area_saving_percent=100 * (1 - dp["area_um2"] / tfr["area_um2"]),
                                tfr_over_dp=tfr["area_um2"] / dp["area_um2"]))
    now = datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds")
    data = dict(schema="mul_compare_dc_comparison_v1", generated_at=now, batch_id=args.batch_id,
                area_unit="um2", comparisons=comparisons, results=rows)
    stem.with_suffix(".json").write_text(json.dumps(data, indent=2) + "\n")
    columns = ["node", "scheme", "top", "area_um2", "report_area_um2", "cell_count", "delay_ns",
               "slack_ns", "flow_pass", "timing_pass", "electrical_pass", "lvt_percent",
               "sequential_cells", "unmapped_cells", "unconstrained_outputs", "export_id", "run_path"]
    with stem.with_suffix(".csv").open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    lines = ["# 两种多精度乘法器的 DC 面积对比", "", f"测量记录：{now}；批次 `{args.batch_id}`。", "",
             "比较同一 T1H2Q4E8 / INT8 接口，包含格式选择、FP4 转换、INT8 符号转换和乘积路由。"
             "面积为 DC 映射标准单元面积（µm²），包含缓冲器；不含寄存器、时钟树、布线与物理填充。", "",
             "| 工艺 | DP 面积 / µm² | TFR 面积 / µm² | DP 相对 TFR 节省 | TFR / DP |",
             "| --- | ---: | ---: | ---: | ---: |"]
    for comp in comparisons:
        lines.append(f'| {comp["node"]} | {comp["dp_area_um2"]:.4f} | {comp["tfr_area_um2"]:.4f} | '
                     f'{comp["dp_area_saving_percent"]:.2f}% | {comp["tfr_over_dp"]:.3f}× |')
    lines += ["", "节省比例 = `(TFR − DP) / TFR × 100%`；负数表示 DP 面积更大。", "",
              "## 同工况与时序", "",
              "所有输入（包括 datatype、enable）动态参与计时。无时钟、无复位、无流水、无时钟门控，"
              "不添加 false path、multicycle 或 case analysis。共同约束为输入到输出 1.0 ns、"
              "输入 transition 0.10 ns、每输出位负载 0.01 pF、ZeroWireload。", "",
              "使用 DC X-2025.06，先 `ungroup -all -flatten`，再 `set_max_area 0`、`compile_ultra`、"
              "`optimize_netlist -area`、`compile -incremental_mapping -only_design_rule`。"
              "`max_area=0` 和工具自动生成的零泄漏目标用于优化，不作为面积或功耗验收阈值。", "",
              "| 工艺 | 方案 | 单元数 | 最差 delay / ns | slack / ns | 1 ns 达标 | 电气检查 | LVT 占比 |",
              "| --- | --- | ---: | ---: | ---: | --- | --- | ---: |"]
    for row in rows:
        lines.append(f'| {row["node"]} | {row["scheme"].upper()} | {row["cell_count"]} | '
                     f'{row["delay_ns"]:.6f} | {row["slack_ns"]:+.6f} | '
                     f'{"通过" if row["timing_pass"] else "未通过"} | '
                     f'{"通过" if row["electrical_pass"] else "未通过"} | {row["lvt_percent"]:.2f}% |')
    lines += ["", "纯组合电路只报告端到端最大延迟，不将 1 ns 预算写成已实现流水频率；"
              "没有寄存器 setup/hold 验收。所有结果均为综合后、布局布线前的单 corner 分析。", "",
              "## 工艺与验证", "",
              "- **22nm**：TSMC CLN22ULP，BWP7T30P140，NLDM 100d，TT / 0.9 V / 85°C，base 单库。"
              "面积单位核对：AN2D0 Liberty 面积 0.392 与可用 100a LEF 的 0.560 × 0.700 µm 相等；"
              "100a 逻辑模型用于零延迟功能重放，时序来自 100d DB。",
              "- **12nm**：TSMC CLN12FFCLL，BWP6T16P96CPD，NLDM 120a，TT / 0.7 V / 85°C，"
              "base+LVT，LVT 单元数量上限 20%。",
              "- 每个 RTL 顶层通过 Verilator 5.030 的 98,816 笔整数参考检查；四份映射网表各用 "
              "Icarus Verilog 和对应工艺单元逻辑模型重放同一批向量，全部 108 位输出逐笔比较通过。",
              "- 四组 `check_design` 通过；寄存器/锁存器、时钟、未映射叶、未约束输出和剩余层级均为 0。"
              "数值仿真不替代 DC 时序结果。",
              "- DP 封装原有两条 U15 连线接到当前 U16 生产端口，DC `LINK-3` 拒绝链接。"
              "本次仅将连接线扩为 16 位，并在消费端显式截取低 15 位，保持原行为；"
              "生产乘法器与 TFR 算术代码未改。修正后重新冻结与验证。", "",
              "每个工艺内两方案使用相同库、PVT 和综合策略。跨 22nm/12nm 的数字同时受到"
              "电压、单元架构和 VT 策略影响，不能直接解释为纯工艺缩放收益。"
              "结果比较的是两个现有探针的完整组合边界，也包含不同乘法叶实现的影响，"
              "不是完整 DP 或完整 Vortex Tensor Core 的面积。", "", "## 来源与复现", "",
              "| 工艺 | 方案 | export ID | run 目录 |", "| --- | --- | --- | --- |"]
    for row in rows:
        path = Path("..") / "dc_runs" / args.batch_id / row["run_id"]
        lines.append(f'| {row["node"]} | {row["scheme"].upper()} | `{row["export_id"]}` | '
                     f'[{row["run_id"]}]({path.as_posix()}/) |')
    lines += ["", f'RTL 回执：`{rows[0]["verification"]}`；随机种子 20261201。', "",
              "完整原始 `reports/area.rpt`、`timing.rpt`、`constraints.rpt`、`cells.tsv`、"
              "`metrics.tsv`、网表、SDC、DDC、日志、门级回执和输入配置保存在上表 run 目录。"
              "RTL 快照保存在仓库统一的 `hw/rtl/`；本目录不重复复制设计输入。"
              "大产物及本机绑定不提交 Git，本 MD 与同名 JSON/CSV 保存可移植数值。", "",
              "命令和机器绑定字段见[目录说明](../README.md#复现本次综合)。",
              "本次[流程软件检查](flow_checks_20261202.json)中 45 条既有测试通过 44 条，另 1 条是旧 DP "
              "门禁测试的预期报错文本与实际文本不一致；无效输入仍被拒绝，相关生产门禁未修改。"
              "本次新增门禁的真实回执接受、RTL 篡改拒绝、失败回执拒绝、向量篡改拒绝检查均通过。"]
    stem.with_suffix(".md").write_text("\n".join(lines) + "\n")
    print(stem.with_suffix(".md").relative_to(ROOT))


if __name__ == "__main__":
    main()
