> 功能：记录多精度 DP / Cube 规格的主要架构演进与当前文件索引；范围：v1.9 至 v2.0 核心架构变更对照；版本：v2.0.1；修改时间：2026-12-02 22:41:56 +08:00；对应代码：[dp_top.v](../verilog/top/dp_top.v)、[files.f](../verilog/files.f)。

# 规格版本记录（CHANGELOG）

按 [文档控制规则](document-control.md)，本记录仅保留相邻两个主要版本（**v1.9 → v2.0**）的核心架构变更对照与当前生效索引；更早历史（v1.0–v1.8）完整保存于 Git 历史。

---

## v2.0.1（2026-12-02）

针对 `dp_top` 的时序重排组合算术。Base Lane 使用寄存后格式使能、并行尾数乘法和组级指数比较。组内缩放采用窄 E 组和。共享后端对五源以内并行预计算对齐差值，并将负零归约移至 S7。S8 并行计算正规与次正规窗口。格式、位宽、L8 和 II=1 合同沿用 v2.0。

## v2.0（2026-12-02）：统一微架构定版与单一参数化顶层

### 核心架构变更对照（v1.9 → v2.0）

| 变更项 | ~~v1.9 旧合同~~ | **v2.0 当前定版合同** | 原因与收益 |
|---|---|---|---|
| **精度对齐窗口** | ~~`LOCAL_W = 28`，`GLOBAL_W = 40`~~ | **`LOCAL_W = 27`，`GLOBAL_W = 37`** | 经 `dataset_v1`（308,500 笔）对标 NVIDIA B200 精准定标，缩减 S3/S6 移位器、叶子寄存与 CSA 面积功耗，同时保持精度齐平 |
| **顶层组织架构** | ~~多份独立顶层核（`dp_top` / `dp_top_mixed` / `dp_top_lowp` / `dp_mixed_global_align`）~~ | **唯一参数化 `dp_top.v`（1..16 Group）+ 12 薄壳 Wrapper** | 删除 3 份重复顶层核，一套代码支持任意 `(Base, QE, Q, E)` 算力配比，通过 `ALLOW_INT8 / HAS_HETERO` 静态零开销裁剪 |
| **Group S5 出口与 S6 对齐** | ~~Group 输出 `out_z`，`dp_global_align` 保留 `in_z` 与 `PRECOMPUTED_EXPONENT=0` 分支~~ | **四类 Group 统一 S5 6-端口（`out_anchor` + `out_compare_exp`，彻底移除 `out_z` / `in_z`）** | 消除冗余 10-bit 减法器，使 `Full / QE / Q / E` 四类 Group 在 `dp_top` 即插即用 |
| **S3 / S6 符号取反** | ~~S3 与 S6 逐源独立宽补码加法器~~ | **1 级 XOR 反码 + `cin_sum` 送入 S4/S7 CSA 吸收** | 彻底移出 S3 (28b) 与 S6 (37b) 关键路径进位链 |
| **C 通路对齐与 INT32** | ~~C 走双向移位器，`dp_c_unpack` 保留 INT32 取反~~ | **C 走单向 24-bit 右移（`dp_rtz_shift`），移除 INT32 取反** | 利用 S5 C 天然 MSB 对齐（`z_C = 0`）特性省去双向移位器 |
| **S7 CSA 与 S8 舍入** | ~~独立 `dp_mixed_csa_sum`；S8 含多比较器 Subnormal 路径~~ | **统一可扩展 `dp_final_csa_sum`（2..18 源对称压缩树）+ 无比较器 26b 5 级 sticky Subnormal 移位与 25b RNE** | 一套后端无缝覆盖 4G~16G，缩短 S8 关键路径 |
| **Lane / Group 专用化** | ~~独立 E64 保留旧合同、`ARCHITECTURE_V19` 宏切换~~ | **全面重构 `dp_lane_{full,qe,q,e}` 与 `dp_group_{full,qe,q,e}`，统一 2 层解码原语，取消旧版本宏** | 代码大幅精简，4 类 Group 跨配比 100% SHA-256 逐比特等价 |
| **验证与功耗数据体系** | ~~旧 CModel + Verilog TB + `test/data/power/` JSONL~~ | **统一 Verilator C++ 评测框架（`test/dp_top_eval/`）+ `dataset_v1`（B200 定标）+ `dataset_power_multik_v1/<fmt>/K<xx>/`（同源 Qwen3-8B 1,024 笔统一功耗 + 1,024 笔多 K 边界）** | 9 配比多 K 回归仅 ~3 秒，确保后续跨配比 GLS→SAIF 功耗对比完全同源公平 |

---

## 当前生效规格文档索引（共 21 份）

- **总入口与治理**：[README.md](README.md) · [document-control.md](document-control.md) · [CHANGELOG.md](CHANGELOG.md)
- **系统与阵列边界**：[system/system-scope.md](system/system-scope.md) · [system/tensorcore.md](system/tensorcore.md) · [system/dp-group.md](system/dp-group.md)
- **DP 总纲与验证/PPA**：[dp/README.md](dp/README.md) · [dp/verification-and-ppa.md](dp/verification-and-ppa.md)
- **公共合同**：[dp/common/numerics-and-formats.md](dp/common/numerics-and-formats.md) · [dp/common/stage-bitwidths.md](dp/common/stage-bitwidths.md) · [dp/common/interface-and-layout.md](dp/common/interface-and-layout.md)
- **Lane 层**：[dp/lane/README.md](dp/lane/README.md) · [special.md](dp/lane/special.md) · [mul.md](dp/lane/mul.md) · [dp_lane_full.md](dp/lane/dp_lane_full.md) · [dp_lane_qe.md](dp/lane/dp_lane_qe.md) · [dp_lane_q.md](dp/lane/dp_lane_q.md) · [dp_lane_e.md](dp/lane/dp_lane_e.md)
- **Group 层**：[dp/group/README.md](dp/group/README.md) · [dp_group_full.md](dp/group/dp_group_full.md) · [dp_group_qe.md](dp/group/dp_group_qe.md) · [dp_group_q.md](dp/group/dp_group_q.md) · [dp_group_e.md](dp/group/dp_group_e.md)
- **DP-Top 层**：[dp/dptop/README.md](dp/dptop/README.md) · [pipeline-and-backend.md](dp/dptop/pipeline-and-backend.md) · [ratio-composition.md](dp/dptop/ratio-composition.md)
