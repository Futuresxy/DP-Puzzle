# 单 DP 的 DC 与功耗精简方案（v2.0 审校定稿）

基于统一参数化 `dp_top` 与全部 14 种薄壳配比（默认 `LOCAL_W=27`、`GLOBAL_W=37`、`L=8`、`II=1`），将新版 Verilator 验收、Design Compiler 综合、VCS 门级 SAIF 与 Power Compiler 功耗串成一条统一、零冗余、可复核的自动化链路。[当前 DP 规格](../src/spec/dp/README.md) · [配比合同](../src/spec/dp/dptop/ratio-composition.md) · [数据集与 GLS 规范](../test/doc/datasets-and-power-gls.md)

```text
registry.py (配比四元组 & 原生 K) + 冻结 RTL (hw/rtl/DP_verilog_*) + Verilator 验收 (test/runs/dp_top_eval/)
    └─ hw/dc_syn/scripts/run_dc.py：每个物理配比综合一次 → mapped.v / .ddc / .sdc / reports/ / summary.json / README.md
         └─ hw/power/scripts/run_power_v2.py：每种兼容精度重放一次 → 合法全模式清零初始化 + 1,024 笔 Qwen3-8B
              → 冻结 RTL 参考核对 (dut_out.bin) → VCS 门级 SAIF (512 稳态周期) → Power Compiler → power_summary.{json,csv} / README.md
```

---

## 1. 公共输入与最小可信门禁

- **配比与原生 K 单一来源**：从 [test/dp_top_eval/registry.py](../test/dp_top_eval/registry.py) 统一读取 14 种配比四元组 `(BASE, QE, Q, E)`、支持格式、物理组数 `GROUPS`、HiF4 槽位数 `HIF4_GROUPS` 与各格式原生 `K`；RTL 验证、DC、GLS TB 与功耗计算共用同一定义，不再在多处脚本里手写字典。
- **DC 顶层选型（命名薄壳优先）**：
  - 14 种标准配比默认综合各自的薄壳顶层 `dp_top_<profile>`（如 `dp_top_t8h16q32e64` 对应 `dp_top`，`dp_top_q64`、`dp_top_t8h16q96e64`、`dp_top_t8h16q128e64`、`dp_top_t8h16q64e128` 等），仅向 `elaborate` 显式传入 `-parameters "LOCAL_W=27,GLOBAL_W=37"`；避免所有配比在 DC 里共用同一个模块名 `dp_top` 造成网表与运行目录冲突，同时保持 `dp_top_q64` 无冗余 HiF4 端口。
  - 自定义非标准四元组（`--profile custom`）仍支持直接以 `dp_top` + 完整参数列表展开。
- **v2.0 RTL 门禁（取代旧 v1.x CModel 门禁）**：
  - 综合入口显式传入 `--verify-run <test/runs/dp_top_eval/.../<profile>>`（由 `test/run_dp_top_eval.py --power-multik` 生成），门禁统一核对：冻结目录 `hw/rtl/<export_id>/` 指纹未篡改、`summary.json` 中 `profile / (B,QE,Q,E) / LOCAL_W / GLOBAL_W` 一致、所有兼容格式通过且 `int_exact=True`、`special_pass=True`。
  - 历史 v1.x 门禁（`scripts/dp_rtl_gate.py` 旧路径）继续保留供历史归档查询，不阻塞 v2.0 流程。
- **人读 `README.md` + 机读 `summary.json` 双轨输出**：每次 DC / Power 运行只维护一份精炼 `README.md` 供人审阅，同时写出精简 `summary.json` 供下游 Power 脚本、汇总报表与 `ratio_dse` 稳定读取（不再正则解析 Markdown）；不再生成逐文件 `hashes.json` / `outputs.sha256.json`。
- **工具与工艺路径隔离**：工艺/PVT 与时序约束放入仓库内 JSON（`hw/dc_syn/configs/technologies/`、`hw/dc_syn/constraints/`）；本机 EDA 命令、`.db` 与单元仿真模型路径仅放在被 Git 忽略的 `machine.local.json`。

---

## 2. `hw/dc_syn`：综合、面积与时序

沿用并升级 [hw/dc_syn/scripts/run_dc.py](dc_syn/scripts/run_dc.py) 与 [hw/dc_syn/templates/DC.tcl](dc_syn/templates/DC.tcl)（保留已验证的 Multi-Vt、`hold_fix`、层级保持与质量门禁）：

1. **一次综合供全精度测功耗**：按 `profile × technology × constraints` 综合一次；支持 `dp-1000mhz.json`（N12 TT 0.7V 85°C 1.0 GHz，ICG 开启，首轮基线）与 `dp-1410mhz.json`（1.41 GHz 独立约束）。
2. **保留关键 Signoff 门禁**：
   - Multi-Vt 硬约束（`lvt ≤ 20%`）、`set_fix_hold` 自动修 hold、电气规则（max_cap/max_tran）、`check_timing` 零未约束警告、`unresolved_leaf_count == 0`（拒绝 GTECH/黑盒）；
   - 将综合执行有效（`synthesis_valid`）与目标时序/电气/VT 全部达标（`flow_pass`）分开记录；
   - 修复 `DC.tcl` 对 `dp_top*` 的通配匹配，确保 `dp_top_q64` 及全部 14 种顶层均输出 `S1..S8` 分级时序报告（`dp_stages.tcl`）。
3. **标准运行目录结构**：

```text
hw/dc_syn/runs/dc_<top>_<MMDDHHMM>/
├── README.md                 人读总览：验证来源、参数、工况、命令与面积/时序/VT/ICG 结论
├── summary.json              机读摘要（供 hw/power 与批量对比直接读取）
├── inputs/                   resolved.json、resolved.tcl 与实际执行脚本副本
├── netlist/
│   ├── <top>_mapped.v        VCS 门级仿真输入
│   ├── <top>.ddc             Power Compiler 输入
│   └── <top>.sdc             同一网表的原约束
├── reports/                  area.rpt、area_hierarchy.rpt、qor.rpt、timing_setup/hold/S1..S8.rpt、
│                             check_timing.rpt、constraints.rpt、clock_gating.rpt、threshold_voltage_group.rpt、quality.tsv
└── logs/                     dc.stdout.log、dc.stderr.log、command.log
```

---

## 3. `hw/power`：门级活动与真实负载功耗

以 [hw/power/scripts/run_power_v2.py](power/scripts/run_power_v2.py) + 共享向量打包器 [v2_vectors.py](power/scripts/v2_vectors.py) + 参数化测试台 [dp_power_tb.sv.in](power/tb/dp_power_tb.sv.in) + [power.tcl](power/tcl/power.tcl) 组成统一流程（彻底解除对历史 CModel / `inputs.txt` / `iverilog` 的依赖）：

1. **同源二进制激励与非参与组静默**：
   - 直接读取 `test/testdata_arch/data/dataset_power_multik_v1/<fmt>/K<native_K>/` 的前 **1,024 笔** Qwen3-8B 真实 GEMM 切片，复用与 Verilator 评测完全一致的打包逻辑（TF32 低 13b 清零、MXFP6 低 2b 清零、块缩放广播 `gpb=1/2/4`、紧凑 HiF4 `e1/e2`）。
   - **异构配比功耗口径**：未参与当前格式的扩展 Group 端口严格保持静态 `0`（不灌 `0xFF` 毒值），真实反映时钟门控与输入隔离后的功耗。
2. **合法全模式清零初始化（消除门级非复位寄存器 X 态）**：
   - 本设计数据通路采用无复位、带精度门控的 `dp_lib_DFFE`；门级仿真 `t=0` 时所有非复位触发器均为 `X`。
   - 在 1,024 笔正式负载之前，自动前置一段**合法全模式零数据 + 单位 Scale 初始化序列**（覆盖该物理配比支持的每个门控桶，每代表格式 16 拍，绝不使用 `force`），在进入工作负载前把全芯片所有精度门控 DFF 清零至确定态，确保稳态窗口内 **0 个真实功耗引脚含 `X/Z`**。
3. **频率参数化 TB 与三端逐比特核对**：
   - `dp_power_tb.sv.in` 从 DC run 的 `constraints.period_ns` 自动派生 `HALF_PERIOD_FS` 与 512 周期测量窗时长 `WINDOW_DURATION_FS = 512 * PERIOD_FS`（1.0 GHz 为 `512 ns`，1.41 GHz 为 `363.12064 ns`），并用 `` `ifdef HAS_HIF4 `` 兼容无 HiF4 端口的 `dp_top_q64`。
   - 先用冻结 RTL（Verilator 或 VCS 零延迟 RTL 模式）重放完整 `init + 1,024` 序列，生成 `expected.txt` 并将 1,024 笔负载结果与 Verilator 验收的 `dut_out.bin[0..1023]` 做 **100% 逐比特交叉比对**；再用 VCS 跑映射网表 + N12 单元模型，逐拍核对 `out_d / out_d_datatype / out_last / L=8 / II=1`，确认全量一致后才采信原生门级 SAIF。
4. **Power Compiler 显式注释审计与指标输出**：
   - 读取该 DC run 的原 `.ddc`、匹配 `.db` 与压缩 SAIF（保留 `power.tcl` 的时钟转换时间 `set_annotated_transition` 与全引脚活性导出）。
   - 核对 `Nets / Ports / Pins` 显式注释 100%、真实功耗引脚无 `X/Z`、时长与 `512 * PERIOD_FS` 一致，并按实际频率 `1e15 / PERIOD_FS` 校验翻转率（而非写死 1 GHz）；确遇 VCS 省略引脚时仅允许经网表证明的电气等价标量/常量补全并记录日志。
   - 输出 `Internal / Switching / Dynamic / Static / Total (mW)`、原生 `K` 下的 **`pJ/MAC`** 与关断时钟引脚占比；口径明确标注为**综合后、零延迟门级活动、CTS/布线前窗口平均功耗**。
5. **标准运行目录结构**：

```text
hw/power/runs/power_<name>/
├── README.md                 本次批量/单点功耗总览（DC run、工况、格式表与 pJ/MAC）
├── power_summary.json        机读汇总指标（供画图与 ratio_dse 直接读取）
├── power_summary.csv         平面对比表
└── <top>__<format>/
    ├── README.md             单点配置、窗口、GLS 核对、注释覆盖与功耗结论
    ├── power_audit.json      单点完整机读审计结果
    ├── activity.saif.gz      门级 SAIF（原始与补全后按需压缩保留）
    ├── power.rpt             总功耗报告
    ├── hierarchy_power.rpt   层级功耗报告（供七类功能拆解）
    └── run.log               RTL 参考比对、VCS GLS 与 Power Compiler 日志
```

---

## 4. 清理策略与分阶段验收路线

- **中间临时文件自动收口**：编译缓存（`simv`、`csrc`、`verilator_obj`）、未压缩 `.saif` 与临时 `work/` 放在临时构建目录，成功后自动清理；失败时保留完整日志与复现所需最小输入。已冻结 RTL（`hw/rtl/`）与二进制负载（`test/testdata_arch/`）就地只读引用，不复制。
- **离线接口验收（当前无 EDA 机即刻执行）**：
  - 覆盖 3 类典型配比（同构全精度 `t8h16q32e64`、异构 Base+Q `t8h16q96e64`、无 HiF4 端口纯 Q `q64`）与 2 套频率约束（`1.0 GHz` / `1.41 GHz`）；
  - 离线实测 `run_dc.py check/prepare` 门禁与 Tcl 生成、用 Verilator 实跑新版 `dp_power_tb.sv` 验证合法初始化序列 + 1,024 笔 Qwen3-8B 输出与 `dut_out.bin` **100% 逐比特一致** + 512 周期窗口时长精确；
  - 用夹具覆盖错误 scope、SAIF 含 X/Z、注释率不足、GLS 输出不匹配等异常阻断。
- **EDA 机器首轮实测路线**：
  1. 首个端到端验证点：`T8H16Q32E64 / BF16 (K=16)` @ N12 TT 1.0 GHz，走通 `DC → VCS GLS SAIF → Power Compiler` 全链路；
  2. 第二个异构验证点：`T8H16Q96E64`（跑 `BF16 K=16` 验证 8 个 Q-Group 门控关断，跑 `MXFP8 K=96` 验证全组激活）；
  3. 展开全部目标配比（Base / E 扩展 / Q 扩展 / QE 扩展 / 纯低精度）的 1.0 GHz 与 1.41 GHz 面积、时序、功耗扫描，并将精简结果归档至 `hw/dc_syn/records/` 与 `hw/power/records/`。
