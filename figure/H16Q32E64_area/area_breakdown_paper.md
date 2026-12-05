# DP 功能面积分解

![T8H16Q32E64 DP 的六类功能面积环图，总面积为 14,276.653 µm²](out/dp_top_1200mhz_area_breakdown.png)

在 N12 TT、0.7 V、85 °C 下，T8H16Q32E64 DP 在 1.20 GHz 的综合标准单元面积为 14,276.65 µm²，包含组合逻辑、流水寄存器和时钟门控。复用尾数乘法（24.8%）和移位对齐（22.9%）占比最高，合计 47.7%。解包和累加缩放分别占 19.0% 和 18.0%，末端 FP32 输出占 2.3%。 [面积数据](../../hw/lab/dp_top_area_breakdown/2026-12-04-v1/data.csv) · [矢量 PDF](out/dp_top_1200mhz_area_breakdown.pdf)

复用尾数乘法包括 S2 的 `u_mantissa_mul_bank`，移位对齐包括 S3 的 `u_local_alignment` 和 S6 的 `u_global_alignment`。数据解包包括 S1 的 A/B 和 scale 解包，以及 S5 的 `u_c_unpack`。累加与缩放包括 scale 系数乘法、S4 的 lane 压缩与求和、S5 的组求和与缩放，以及 S7 的 `u_final_sop_tree`。FP32 输出包括 S8 的 `u_fp32_output` 和结果选择。专用结果寄存器计入所属功能。独立的前端指数逻辑、共用控制、其余转发寄存器和时钟门控单元计入 Others。 [模块与寄存器归属](../../hw/lab/dp_top_area_breakdown/2026-12-04-v1/report.md#s1-s8-如何映射到六类)
