# DC 实验记录与最新结果

**最新 1.00 GHz 基线**汇总 14 种现行配比，含独立 Q32。各配比关联同工况的面积、时序和综合网表，并且覆盖 37 个实测功耗点。 [完整汇总](../../power/records/latest_14_dp_n12_1000mhz_20261204.md) · [JSON](../../power/records/latest_14_dp_n12_1000mhz_20261204.json)

2026-12-04 清理后，`runs/` 保存 14 种基线及其修复链，以及同源 `dp_top`、Q32E64 高频运行。其余历史数值保留在本页各批次记录。 [原始产物可用状态](../maintenance/current_14_artifacts_cleanup_20261204.json)

## 2026-12-04 · 基础 `dp_top` · BF16 DIMK

同源全精度基础 Group 按 1、2、4、8、16 组展开，比较 BF16 K=4、8、16、32、64 在 N12 TT 1.00 GHz 目标下的综合面积和时序。 [实验结果](dp_top_dimk_n12_1000mhz_20261204.md) · [JSON](dp_top_dimk_n12_1000mhz_20261204.json) · [CSV](dp_top_dimk_n12_1000mhz_20261204.csv)

## 2026-12-04 · `dp_top` 与 Q32E64 · N12 高频验证

现用乘法器复用 RTL 的 `dp_top` 通过 1.20 GHz，Q32E64 通过 1.30 GHz。报告给出各次修复、1.41 GHz 试验和原始网表。 [高频实测](dp_top_q32e64_n12_frequency_20261204.md) · [JSON](dp_top_q32e64_n12_frequency_20261204.json) · [CSV](dp_top_q32e64_n12_frequency_20261204.csv)

`dp_top` 的 1.20 GHz 通过网表提供整单元和纯组合逻辑两种面积口径，整单元把专用输出寄存器计给产生数据的功能。 [面积拆解](dp_top_area_breakdown_1200mhz_20261204.md) · [六类环图 PDF](../../../figure/H16Q32E64_area/dp_top_1200mhz_area_breakdown.pdf)

## 2026-12-04 · 独立 Q32 · N12 TT / 1.00 GHz

综合面积 **6,761.263103 µm²**，setup、hold、电气和 LVT 门禁通过。保留映射 Verilog、DDC 和 SDC。 [面积与时序](q32_n12_1000mhz_20261204.md) · [JSON](q32_n12_1000mhz_20261204.json) · [CSV](q32_n12_1000mhz_20261204.csv) · [MXFP8 E4M3 功耗](../../power/records/q32_n12_1000mhz_nonzero_c_20261204.md)

## 2026-12-04 · 复用乘法器版 DP v2.0 · N12 TT / 1.00 GHz

13 种配比通过 setup、hold、电气和 25% LVT 门禁。使用 `274e5a8` 的共享乘法器 RTL，ICG 开启，各配比保留映射 Verilog、DDC 和 SDC。 [面积与时序](dp_v20_n12_1000mhz_20261204.md) · [JSON](dp_v20_n12_1000mhz_20261204.json) · [CSV](dp_v20_n12_1000mhz_20261204.csv) · [同批非零 C 功耗](../../power/records/v20_n12_1000mhz_nonzero_c_20261204.md)

## 2026-12-04 · 复用乘法器版 DP v2.0 · N12 TT / 1.10 GHz

13 种非基础配比均产出有效映射，6 种通过 setup、hold、电气与 25% LVT 门禁。RTL 取自 `274e5a8`。记录收录选用网表、时序、面积及增量修复。 [验收记录](dp_v20_n12_1100mhz_20261204.md) · [JSON](dp_v20_n12_1100mhz_20261204.json) · [CSV](dp_v20_n12_1100mhz_20261204.csv)

## 2026-12-02 · dp_top v2.0.1 · N12 TT / 1.30 GHz

本次综合产出有效映射与报告，全门禁未通过。1.30 GHz 保留为本次验收工况。 Setup 与 hold 最差裕量为 +0.033 / -63.656 ps，LVT 为 25.37%。 [验收记录](dp_top_v2_0_1_n12_1300mhz_20261202.md) · [JSON](dp_top_v2_0_1_n12_1300mhz_20261202.json) · [CSV](dp_top_v2_0_1_n12_1300mhz_20261202.csv)。

## 2026-12-02 · dp_top v2.0.1 时序优化 · N12 TT / 1.41 GHz

[RTL 优化、功能验收与时序对比](dp_top_v2_0_1_n12_1410mhz_20261202.md) · [JSON](dp_top_v2_0_1_n12_1410mhz_20261202.json) · [CSV](dp_top_v2_0_1_n12_1410mhz_20261202.csv)。保持 L8 / II=1。一次完整综合及一次 DDC 增量收敛后，面积为 17,809.109 µm²，setup/hold WNS 为 −9.697 / −43.745 ps，LVT 为 21.24%，1.41 GHz 门禁仍有违例。

## 2026-12-02 · dp_top v2.0 时序基线 · N12 TT / 1.41 GHz

[面积与时序](dp_top_v2_n12_1410mhz_20261202.md) · [JSON](dp_top_v2_n12_1410mhz_20261202.json) · [CSV](dp_top_v2_n12_1410mhz_20261202.csv)。面积 16,189.231 µm²，setup/hold WNS 分别为 −144.364 ps 和 −64.831 ps。LVT 20.27% 超出 20.00% 上限。工况为 TT、0.7 V、85 °C、LOCAL27/GLOBAL37，ICG 开启。

以下 2026-11 批次为历史对照，工况为 N12 TT、0.7 V、85 °C，1 GHz，L8 / II=1，LOCAL28 / GLOBAL40。面积和时序均来自综合后、CTS/布线前。

## 2026-11-12 扩展批次

- Q64E64：[面积与时序](q64e64_n12_1000mhz_20261112.md) · [JSON](q64e64_n12_1000mhz_20261112.json) · [CSV](q64e64_n12_1000mhz_20261112.csv)。面积 24015.384704 µm²，全部门禁通过。
- E192：[面积与时序](e192_n12_1000mhz_20261112.md) · [JSON](e192_n12_1000mhz_20261112.json) · [CSV](e192_n12_1000mhz_20261112.csv)。面积 26620.010691 µm²，全部门禁通过。
- E256：[面积与时序](e256_n12_1000mhz_20261112.md) · [JSON](e256_n12_1000mhz_20261112.json) · [CSV](e256_n12_1000mhz_20261112.csv)。面积 29692.809442 µm²，全部门禁通过，保持 L8/II=1。
- [前三种扩展比较](first_three_expansions_20261112.md)：E256 展开 MAX/移位等组合边界，其余时钟、IO、电气和编译预算一致；层级策略差异显式记录。
- Q96E192/Q128E256 的现用结果见页首 14 配比基线。

此批次的原始 DC 运行及 Q64E64 执行源码归档已清理。历史报告中的 run ID 和来源信息继续保留。

## 原六种 DP 历史结果

[完整面积/时序报告](v19_six_dp_20261110.md) · [JSON及来源指纹](v19_six_dp_20261110.json) · [功耗记录入口](../../power/records/README.md) · [七类面积图](../../../paper/data/H16Q32E64_area/README.md)

| 架构 | 面积 µm² | setup / hold / 电气 | 最新工作目录 |
|---|---:|---|---|
| T8H16Q32E64 | 16165.122 | PASS / PASS / PASS | [dc_dp_top_11092301](../runs/dc_dp_top_11092301/) |
| T8H16Q32E96 | 18863.272 | PASS / PASS / PASS | [dc_dp_top_t8h16q32e96_11092351](../runs/dc_dp_top_t8h16q32e96_11092351/) |
| T8H16Q32E128 | 21596.406 | PASS / PASS / PASS | [dc_dp_top_t8h16q32e128_11092351](../runs/dc_dp_top_t8h16q32e128_11092351/) |
| T8H16Q64E128 opt | 27191.145 | PASS / PASS / PASS | [dc_dp_top_t8h16q64e128_opt_11092351](../runs/dc_dp_top_t8h16q64e128_opt_11092351/) |
| E64 | 5644.136 | PASS / PASS / PASS | [dc_dp_top_e64_11080854](../runs/dc_dp_top_e64_11080854/) |
| Q32E64 | 11695.215 | PASS / PASS / PASS | [dc_dp_top_q32e64_11092358](../runs/dc_dp_top_q32e64_11092358/) |

工作目录内：`reports/` 查看面积/时序/电气，`netlist/` 保存网表、DDC、SDC，`inputs/resolved.json` 绑定 RTL 快照、参数、工况和原验证回执。

表内运行目录属于历史路径，原始产物已于 2026-12-04 清理。历史报告和修复链回执继续保存。 [历史修复链](../maintenance/final_six_dependency_retirement.json)

## 历史数值与对比

2026-11-10 用户授权清理历史运行大产物。**本目录历史 MD/JSON/CSV 全部保留；旧报告中的 runs 链接不保证仍存在。历史数值可比较，已清理批次不能再声称具备完整本地复现材料。**

| 实验 | 记录 | 原始产物状态 |
|---|---|---|
| v1.9 六架构 | [面积与时序](v19_six_dp_20261110.md) | 保留数值，原始运行已清理 |
| v1.8 电气修复 | [修复记录](dp_top_v18_electrical_repair_20261109.md) | 保留数值，原始运行已清理 |
| v1.8 首次综合 | [首次记录](dp_top_v18_n12_1000mhz_20261109.md) | 原电气违例运行已删除 |
| 固定解包优化 | [优化对比](fixed_unpack_20261109.md) | 旧 run 已清理 |
| 原精度门控六架构 | [旧汇总](latest_six_dp.md) | 大产物已清理 |
| baseline 精度门控 | [门控对比](precision_register_gating_1108.md) | 大产物已清理 |
| QE 精度门控 | [门控对比](qe_precision_register_gating_1108.md) | 大产物已清理 |

清理逐项清单、保留原因和空间统计：[清理回执](../maintenance/latest_six_artifacts_cleanup_20261110.json)。旧汇总文件名 `latest_six_dp` 是历史名称，不代表当前批次。

## 后续实验记录约定

每次实验新增带日期/版本的 MD 摘要和 JSON/CSV 数据，记录目的、配置、export ID、验证回执、run ID、面积、setup/hold、电气、与基线的差异及限制；更新本页“最新六种 DP”的链接。旧记录不覆盖。清理大产物时更新可用状态和维护回执，保留数值用于长期对比。
