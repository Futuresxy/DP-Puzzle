> 功能：定义单 DP 单元的功能验证、RTL 冻结、DC 综合与门级仿真 SAIF 功耗分析合同；范围：验证门禁、数据集分工与 EDA PPA 证据链；版本：v2.0；修改时间：2026-12-02 10:12:00 +08:00；对应代码：[run_dp_top_eval.py](../../../test/run_dp_top_eval.py)、[test/dp_top_eval/](../../../test/dp_top_eval/)、[test/doc/framework.md](../../../test/doc/framework.md)、[test/doc/datasets-and-power-gls.md](../../../test/doc/datasets-and-power-gls.md)。

# 验证、综合与功耗 PPA 合同（Verification & PPA Contract）

## 1. RTL 实现与代码规范

- **唯一活跃硬件语言**：纯 Verilog-2005（`src/verilog/`），统一文件清单 [files.f](../../verilog/files.f)；SystemVerilog（`src/verilog/systemverilog/`）与历史 CModel 仅作归档参考，不再同步演进。
- **流水寄存器规范**：所有流水触发器统一实例化 `src/verilog/common/` 中的参数化库单元——控制/有效位用带同步低有效复位的 `dp_lib_DFFRU`，数据通路用无复位带使能的 `dp_lib_DFFE`；禁止隐式锁存器与手工生成时钟，时钟门控（ICG）由 DC 工艺库自动插入。
- **单一快照源**：任何仿真、DC 综合与功耗测量前，须通过 [snapshot.py](../../../test/dp_top_eval/snapshot.py) 将源码冻结至 `hw/rtl/DP_verilog_<16位hash>/` 并核验 SHA-256，禁止手工修改快照文件。

## 2. 标准化 Verilator 验证框架

详细流程与命令见 [test/doc/framework.md](../../../test/doc/framework.md) 与 [test/doc/datasets-and-power-gls.md](../../../test/doc/datasets-and-power-gls.md)：

| 验证层级 | 使用数据集 | 目的与通过标准 |
|---|---|---|
| **静态 Lint** | 全部 13 个顶层（`dp_top` + 12 Wrapper） | Verilator 5.050 `-Wall -Wno-UNUSEDSIGNAL -Wno-DECLFILENAME` 须 **0 error / 0 warning** |
| **B200 基准定标** | `dataset_v1`（308,500 笔，固定 4-group） | 验证 `LOCAL_W=27, GLOBAL_W=37` 与 NVIDIA B200 精度齐平（仅在调整数值位宽/舍入算法时重跑） |
| **日常多配比回归** | `dataset_power_multik_v1/<fmt>/K<xx>/`（2,048 笔/份） | 一键验证全部 9 种主配比：`II=1` 原子握手与固定 `L=8` 协议 100% 通过、INT32 零误差、特殊值（含精确 `-0.0`）100% 通过、异构空闲端口灌 `0xFF` 毒值零污染、跨配比同 `(fmt, K)` 输出 100% SHA-256 逐比特一致 |

## 3. DC 综合与 VCS 门级仿真（GLS → SAIF）功耗流程

硬件证据遵循严格顺序：**Spec → 纯 Verilog → 冻结快照 → Verilator 回归 → N12 DC 综合 → VCS 门级仿真（GLS）→ 原生 SAIF → Power Compiler**。

1. **DC 综合（`hw/dc_syn/`）**：
   - 同工况对比：固定 PDK（N12）、PVT（如 TT / 0.7V / 85°C）、目标频率（1.0 GHz / 1.41 GHz）、ICG 开启与统一 IO/负载约束；
   - 必须全部满足 setup / hold、最大转换时间 / 最大电容等电气规则与 VT 门禁；综合面积明确标注为综合后/布线前数据，不冒充版图后面积。
2. **VCS 门级仿真与原生 SAIF（`hw/power/`）**：
   - **唯一功耗激励源**：使用 `dataset_power_multik_v1/<fmt>/K<native_K>/` 的**前 1,024 笔**（索引 `0..1023`，全配比共享同一份 Qwen3-8B `K=256` 真实 GEMM 切片前缀，确保跨配比能效对比绝对公平）；
   - **空闲端口约定**：功耗仿真时非参与扩展端口保持静态 `0`（区别于功能验证的 `0xFF` 灌毒），准确反映门控后的真实切换活动；
   - **GLS 逐比特等价检查**：1,024 笔门级输出 `out_d` 须与同快照、同输入下 Verilator 产出的 `dut_out.bin[0..1023]` **100% 逐比特一致且无 X/Z**；
   - **Power Compiler 审计**：读取 DC `.ddc` + VCS 原生 `.saif`，须满足 **100% 显式引脚注释覆盖率**，同时记录动态功耗（Switching + Internal）、静态漏电功耗、总功耗及按七类功能模块的功耗/面积占比。
