> 功能：记录多精度 DP / Cube 规格的主要架构演进与当前文件索引；范围：v2.0 通用核心与 v2.1 独立 Q32 配比；版本：v2.1；修改时间：2026-12-04 13:42:00 +08:00；对应代码：[dp_top.v](../verilog/top/dp_top.v)、[files.f](../verilog/files.f)。

# 规格版本记录（CHANGELOG）

按 [文档控制规则](document-control.md)，本记录保留 v2.0 与 v2.1 的配比变更。更早版本由 Git 保存。

## v2.1 · 独立 Q32 配比（2026-12-04）

独立 Q 配比从 ~~八个 Q 组，原生 K=64~~ 调整为四个 Q 组，MXFP8 和 MXFP6 的原生 K=32。Q32 的 A/B 各 256 bit、scale 各 32 bit，维持 L8、II=1。Q32、E64 和 Q32E64 构成纯低精度配比。 [配比合同](dp/dptop/ratio-composition.md) · [Q32 RTL 验收](../../test/results/dp-top-q32-20261204.md)

## v2.0 · 参数化计算核心（2026-12-02）

`dp_top` 通过 `(Base, QE, Q, E)` 参数绑定 1 到 16 个计算组，默认对齐位宽为 LOCAL_W=27、GLOBAL_W=37。四类 Group 共用 S5 出口及 S6–S8 后端。 [顶层 RTL](../verilog/top/dp_top.v)

## 当前生效规格文档索引（共 21 份）

- **总入口与治理**：[README.md](README.md) · [document-control.md](document-control.md) · [CHANGELOG.md](CHANGELOG.md)
- **系统与阵列边界**：[system/system-scope.md](system/system-scope.md) · [system/tensorcore.md](system/tensorcore.md) · [system/dp-group.md](system/dp-group.md)
- **DP 总纲与验证/PPA**：[dp/README.md](dp/README.md) · [dp/verification-and-ppa.md](dp/verification-and-ppa.md)
- **公共合同**：[dp/common/numerics-and-formats.md](dp/common/numerics-and-formats.md) · [dp/common/stage-bitwidths.md](dp/common/stage-bitwidths.md) · [dp/common/interface-and-layout.md](dp/common/interface-and-layout.md)
- **Lane 层**：[dp/lane/README.md](dp/lane/README.md) · [special.md](dp/lane/special.md) · [mul.md](dp/lane/mul.md) · [dp_lane_full.md](dp/lane/dp_lane_full.md) · [dp_lane_qe.md](dp/lane/dp_lane_qe.md) · [dp_lane_q.md](dp/lane/dp_lane_q.md) · [dp_lane_e.md](dp/lane/dp_lane_e.md)
- **Group 层**：[dp/group/README.md](dp/group/README.md) · [dp_group_full.md](dp/group/dp_group_full.md) · [dp_group_qe.md](dp/group/dp_group_qe.md) · [dp_group_q.md](dp/group/dp_group_q.md) · [dp_group_e.md](dp/group/dp_group_e.md)
- **DP-Top 层**：[dp/dptop/README.md](dp/dptop/README.md) · [pipeline-and-backend.md](dp/dptop/pipeline-and-backend.md) · [ratio-composition.md](dp/dptop/ratio-composition.md)
