> 功能：定义 group 规格目录与计算边界；范围：全精度基本组与 E16 / Q8 / Q8E16 专用变体的 S1–S5 统一接口；版本：v2.0；修改时间：2026-12-02 02:27:00 +0800；对应代码：[dp_group.v](../../../verilog/group/dp_group.v)、[dp_group_e.v](../../../verilog/group/dp_group_e.v)、[dp_group_q.v](../../../verilog/group/dp_group_q.v)、[dp_group_qe.v](../../../verilog/group/dp_group_qe.v)、[dp_scale_unpack.v](../../../verilog/unpack/dp_scale_unpack.v)、[dp_lzd.v](../../../verilog/arithmetic/dp_lzd.v)。

# group：两 lane 协作、组和与 scale（v2.0）

全精度基本组 `dp_group` 及三类专用变体（`dp_group_e`、`dp_group_q`、`dp_group_qe`）均已完成 **v2.0 微架构重构**（默认 `LOCAL_W = 27`，S5 输出幅值 `MAG_W = 30`，固定延迟 L=5 / II=1），并彻底统一 S5 输出接口为 6 端口 `{out_valid, out_negative, out_magnitude, out_anchor, out_compare_exp, out_special}`（全部移除冗余 10-bit `out_z` 减法器与历史 `ARCHITECTURE_V19` 开关），可直接按任意配比无缝拼接至顶层后端。

## 1. 四类 Group 对比与规格索引

| Group 类型 | 容量与支持格式 | 核心 v2.0 面积/功耗优化 | 详细规格 |
| --- | --- | --- | --- |
| **全精度 `dp_group`** | T2H4Q8E16 + INT8（11 种） | 单减法器 `dp_scale_unpack`；NV/HiF 专属 scale 乘与系数门控；10b `msb_exp`；无加法器 `dp_lzd(30)`；3 段幅值门控 + INT8 元数据门控 | [scale.md](scale.md) · [shared-align.md](shared-align.md) |
| **QE 混合 `dp_group_qe`** | Q8E16（7 种 Q+E） | 2b 模式编码（-8 FF）；删 `r3/r4_scale_exp`（-18 FF）；全级 Q/E 互斥门控；3 段幅值门控；含两 lane 共 **-98 死 FF/group** | [dp_group_qe.md](dp_group_qe.md) |
| **Q 专用 `dp_group_q`** | Q8（4 种 MXFP8/6） | 纯 E8M0 无 scale 尾数乘；接入 v2.0 `dp_lane_q`（-224b 补码链、-24 死 `anchor` FF/group）；无加法器 `dp_lzd(30)` | [dp_group_q.md](dp_group_q.md) |
| **E 专用 `dp_group_e`** | E16（3 种 FP4） | 1b `is_scaled_e` 模式编码（-12 FF）；窄 U22 `dp_lzd`；**22-FF 门控输出幅值**（低 8 位恒零硬连线、-8 死 FF）与 1-FF `r5_nan`（-3 死 FF） | [dp_group_E.md](dp_group_E.md) |

## 2. 统一 S5 输出合同与命名约定

- 内部不再使用易混淆的 `raw_anchor` / `anchor_work`，统一命名为容器顶位指数 `msb_exp`（驱动 `out_anchor`）与前导零归一化指数 `norm_exp`（驱动 `out_compare_exp`）。
- 四类 Group 在 70,000 周期混合随机/边界仿真中已全部验证与 `dp_group` **100% bit-exact**（E: 27,479 笔 / Q: 38,083 笔 / QE: 65,562 笔，全部 0 mismatch）。
- 向下衔接：所有 Group 输出统一接入 [dptop 后端](../dptop/README.md)（S6 全局对齐 → S7 可扩展 CSA → S8 规格化/RNE）。
