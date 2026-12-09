# DP-Puzzle 多精度点积设计的贡献与直接对照

同一个点积单元需要覆盖多种元素编码和块尺度。在保留 BF16/FP16 吞吐及流水接口的条件下，怎样让 FP8/FP6 与 FP4 的峰值吞吐可以分别配置，并在不同配置中保留有价值的硬件复用？DP-Puzzle 将**格式内的数值处理**放到可组合的计算组，将**跨组对齐、累加和舍入**放到公共后端。这样可以直接构造不同配比，比较为每一档新增的硬件。本文以 DP-Puzzle RTL 提交 `c7c71a6` 为准，范围为单 DP。[顶层 RTL](../../src/verilog/top/dp_top.v) · [配比合同](../../src/spec/dp/dptop/ratio-composition.md)

## 三个最接近的对照

| 工作 | 复用做到哪一层 | 公开设计的边界 |
| --- | --- | --- |
| **Ten-Four v3** | TF32、FP16、BF16 共用 11×11 尾数乘法器，FP8 E4M3/E5M2 共用 4×4 乘法路径。按类别形成中间结果后，共用融合对齐和规约后端。支持按编译配置选择格式、按请求指定输入格式。 | 论文的 FP 低端为 FP8，微缩放章节描述 MXFP8、MXBF8 和 MXINT8。固定版本 Vortex TFR 另有 MXFP4、NVFP4 实现，须按源码版本讨论。不同宽度类别的前端分开铺设，保留了各类别的专用实现。 |
| **TransDot，FCCM 2026** | 将标量 FMA、SIMD FMA、融合点积累加放在一套可分区的乘法、移位和加法数据通路中。另设窄 FP4 DP2 前端，将 8 对 FP4 元素先规约为 4 个局部结果，再交给共享通路。 | 表 I 的原生 FP16/E4M3/E2M1 点积分别为 2/4/8 项。该表围绕固定宽度 FPU 下的 $1:2:4$ 并行度，未展示保持 FP16 吞吐、分别增加 FP8 或 FP4 的硬件配置。其 FP4 点积以元素 E2M1 为边界。 |
| **MiniFloats wDotp，2024** | 单元融合两个乘积和一个宽累加值。同位宽的编码变体经内部超格式复用算术。论文 FPU 同时配置 8→16 位和 16→32 位 wDotp，并通过 SIMD 包装提高并行度。乘法旁路也复用于求和。 | 一个 wDotp 始终处理两项。FP8 点积向 FP16 累加，16 位点积向 FP32 累加。该论文的 wDotp 不包含 FP4 或块尺度输入，FPU 同时保留通用运算与随机舍入等能力。 |
| **DP-Puzzle** | 宽、窄乘积复用同一组乘法叶。基础组和 Q、E、QE 扩展组以统一接口接入同一个融合后端。 | 浮点覆盖 TF32、FP16/BF16、MXFP8 E4M3/E5M2、MXFP6 E3M2/E2M3、MXFP4/NVFP4/HiF4。各浮点模式累加到 FP32。当前每笔请求的 A/B 使用同一格式，物理配比由综合前的组数确定。 |

[Ten-Four v3 §III-B、§III-E](https://arxiv.org/html/2512.00053v3) · [TransDot 表 I、§II-B](https://arxiv.org/html/2605.07245v1) · [MiniFloats §4.2、§4.5、图 7 与表 4](https://doi.org/10.3929/ethz-b-000667948) · [DP-Puzzle 端口与合法性检查](../../src/verilog/top/dp_top.v#L99)

三个对象的优势对应不同目标。Ten-Four 的差分矩阵可以复用比较产生的差值，减少选出最大指数后再减法的依赖。TransDot 还保留标量和 SIMD FMA，所以它复用的是通用 FPU 的数据通路。MiniFloats 以指数排序和精确相消旁路处理三项加法，并提供随机舍入。DP-Puzzle 的直接对照应选择相同的点积语义、相同子模块边界或相同吞吐，格式覆盖和算术结构本身可以独立比较。[Ten-Four §III-B](https://arxiv.org/html/2512.00053v3#S3.SS2) · [TransDot §II](https://arxiv.org/html/2605.07245v1#S2) · [MiniFloats §4.2–4.5](https://doi.org/10.1109/TETC.2024.3365354)

## 1. 配比是组配置的结果

T 指 TF32，H 指 FP16/BF16，Q 指 MXFP8/6，E 指 MXFP4/NVFP4/HiF4。DP-Puzzle 的基础组覆盖 T/H/Q/E 及 INT8。Q8 只增加 Q 的 8 项，E16 只增加 E 的 16 项，Q8E16 在同一组上按请求提供 Q 的 8 项或 E 的 16 项。三个扩展组都输出同一组结果接口，保留一套 DP 级的 FP32 `C` 对齐、规约和输出舍入。Q8E16 每条 Lane 有八个 4×4 乘法单元。Q 模式启用前四个并保留指数对齐，E 模式使用八个且隔离 Q 指数通路。Q 和 E 的峰值分别在互斥的格式请求下取得。[组配置 RTL](../../src/verilog/top/dp_top.v#L17) · [Q/E 乘法单元和使能](../../src/verilog/lane/dp_qe_product_bank.v#L24)

| 组配置 | H / Q / E 的 MAC/cycle | 峰值配比 | 同批 N12 / 1 GHz 的综合面积 |
| --- | ---: | ---: | ---: |
| 4 基础组 | 16 / 32 / 64 | 1:2:4 | 13,843.46 µm² |
| 4 基础组 + 4 Q8 | 16 / 64 / 64 | 1:4:4 | 20,110.53 µm² |
| 4 基础组 + 4 E16 | 16 / 32 / 128 | 1:2:8 | 18,366.27 µm² |
| 4 基础组 + 4 Q8E16 | 16 / 64 / 128 | 1:4:8 | 23,209.02 µm² |

四个配置的 H 吞吐、8 拍延迟和启动间隔 II=1 均保持一致，配比随物理组构成在综合前确定。TransDot 的公开 2/4/8 方案提供了等位宽拆分的参照，MiniFloats 的 SIMD wDotp 则提供了固定短点积并行实例的参照。联合扩展的面积增量为 9,365.56 µm²，小于两个已测独立扩展增量之和 10,789.87 µm²，差额为 **13.20%**。这个百分比按增量求和计算。真正同时铺设 Q8 与 E16 的等配比完整 DP 尚待实测。[12 月 4 日共同工况及 run/export ID](../../hw/lab/dp_ratios_1ghz/2026-12-04-v1/README.md) · [配比数据 CSV](../../hw/lab/dp_ratios_1ghz/2026-12-04-v1/data.csv)

对于 1:4:4，还有一条合理的对照路线。将 MXFP4 的 E2M1 元素精确重编码到 E4M3，独立保留 E8M0 尺度，再用每拍 64 路的 FP8 运算通路处理两侧展开的元素，也能提供 64 个 FP4 源元素对的 MAC。每侧 64 项的内部元素载荷会在转换边界从 256 位展开到 512 位，后续仍要计入尺度处理和对齐语义。要在同一频率和 II 下做到 1:4:8，则需每拍处理 128 对 FP4，单靠展开仍受这 64 路乘法能力约束。当前 1:4:4 RTL 已用 Q8 扩展实现相同峰值，原有 E 路径保持 64 项，可用于对照转换成本与专用算术成本。[OCP MX §5–6](https://www.opencompute.org/documents/ocp-microscaling-formats-mx-v1-0-spec-final-pdf) · [1:4:4 实例参数](../../src/verilog/top/dp_top_t8h16q64e64.v#L44)

## 2. 从格式内共享扩展到跨位宽类别的乘法复用

基础 Lane 有两份可重接的四乘法器单元，每份包含 8×8、8×4、4×8、4×4 四个乘法叶。TF32/FP16 将部分积按位权重组，BF16 使用 8×8，Q 使用两个窄乘法位置，E 用四个位置产生独立乘积。INT8 利用主乘法器与交叉部分积形成有符号乘积。S1 将有效幅值整理到统一的 Mantissa 槽位，S2 按模式选通并隔离闲置输入。这个安排的工程收益是让**原本服务宽乘积的叶单元也产生低精度独立乘积**，成本是前端选通、重构加法和模式控制。[基础 Lane 乘法银行](../../src/verilog/lane/dp_mantissa_bank.v#L57) · [部分积重接与重构](../../src/verilog/lane/dp_mul_unit.v#L36)

- **相对 Ten-Four/TFR**，两者都有前端共享。Ten-Four 在近似尾数宽度内共享，固定后续 TFR 的 T/H、FP8、FP4 和整数仍分别实例化。DP-Puzzle 将部分乘法叶跨 T/H/Q/E/INT8 重用。已有 `lab/mul_compare` 在同一功能边界、每格式输出项数及 1 ns 组合预算下，对照固定 Vortex 快照的乘法拓扑，DP-Puzzle 在 12 nm 为 **456.56 对 493.35 µm²，节省 7.46%**，22 nm 节省 **19.85%**。测量覆盖元素乘法、格式选择、FP4/INT8 适配与路由，NVFP4 块缩放、对齐、规约和流水寄存器位于该边界之外。[TFR 分类前端](https://github.com/vortexgpgpu/vortex/blob/d6e0c68bd846d1bb7f79bd3139fdf44e7473cb82/hw/rtl/tcu/tfr/VX_tcu_tfr_shared_mul.sv#L65-L225) · [实验边界与冻结版本](../../lab/mul_compare/README.md) · [面积结果](../../lab/mul_compare/records/dc_area_20261202.md)
- **相对 TransDot**，分解宽乘法与复用部分积已经是先例。具体差异在 FP4 的接入方式。TransDot 将 8 对元素交给专用 DP2 阶段，再把四个局部结果送到通用 FMA/DPA 通路。DP-Puzzle 的基础 Lane 先把 FP4 元素重编码到可用的幅值槽，使元素乘法直接使用同一组乘法叶。其专用 E 路径另外保留窄定点规约。可据此比较复用边界，面积差异需要等功能实验。[TransDot §II-B2–3](https://arxiv.org/html/2605.07245v1#S2.SS2) · [DP-Puzzle E 元素重编码](../../src/verilog/unpack/dp_decode_e_nibble.v)
- **相对 MiniFloats wDotp**，超格式已有统一编码的设计先例。其公布的 SIMD 组织为两份 16→32 位加两份 8→16 位 wDotp，SIMD 输出分别打包两路 16→32 位结果或四路 8→16 位结果。DP-Puzzle 用共享乘法叶、固定组结果接口和可组合扩展，在一个 DP 内覆盖 MXFP8、两种 MXFP6 和三类 FP4，并为这些浮点模式统一提供一个 FP32 累加结果。MiniFloats 的宽化输出和随机舍入是训练设计的独立能力。[MiniFloats §4.2、§4.4–4.5 与图 7](https://doi.org/10.3929/ethz-b-000667948) · [DP-Puzzle 格式枚举](../../src/verilog/parameter/dp_defs.vh#L9) · [FP32/INT32 接口](../../src/verilog/top/dp_top.v#L62)

## 3. FP4 块缩放的直接对照与版本边界

**Ten-Four v3 的论文结论。** §III-E 解释了因为 `C` 提前接入，怎样把共享尺度分摊到 Lane 的乘积，使用 E8M0 做指数补偿。其列举的是 MXFP8、MXBF8、MXINT8。E8M0 是二次幂尺度，这里的指数补偿和 NVFP4 所需的尺度尾数乘法是两件事。[Ten-Four v3 §III-E](https://arxiv.org/html/2512.00053v3#S3.SS5)

**`lab/mul_compare` 对应的 Vortex TFR 快照 `d6e0c68bd`。** NVFP4 先将 A、B 的 UE4M3 尺度尾数相乘为 8 位共享系数，再将每个 2×2 元素尾数乘积乘以该系数。源码以 `tm01` 和 `tm23` 生成四个逐项 4×8 缩放乘积，多项对齐与规约随后完成。该版的 FPGA 路径利用共享乘数打包两个缩放乘积，且 FP4 可接入已有共享后端。在同一快照里，MXFP4 只把两个 E8M0 尺度并入 Lane 指数，因而逐项尺度尾数乘法的观察特指 **NVFP4**。因此，实际顺序是先由两个 FP4 操作数形成元素乘积，再对**元素乘积**施加合成尺度。[旧版 NVFP4 系数与逐项缩放源码](https://github.com/vortexgpgpu/vortex/blob/d6e0c68bd846d1bb7f79bd3139fdf44e7473cb82/hw/rtl/tcu/tfr/VX_tcu_tfr_mul_f4.sv#L294-L429) · [旧版 MXFP4 指数处理](https://github.com/vortexgpgpu/vortex/blob/d6e0c68bd846d1bb7f79bd3139fdf44e7473cb82/hw/rtl/tcu/tfr/VX_tcu_tfr_mul_f4.sv#L248-L263)

**较新上游 TFR `9e37a49d9`。** 此版的 MXFP4 Lane 已在整数坐标中规约。NVFP4 改用查表生成带符号 E2M1 乘积，先在同一个尺度槽内做整数规约，再做一次尺度尾数乘法，只发出一个有效的槽结果。到已核对的 `origin/master` 快照 `ff26417e`，这项改动仍存在。因此，减少逐项缩放是相对 **11 月快照**成立的结构改进。针对更新代码，可直接比较的是 TFR 以独立格式前端和尺度槽接入后端，DP-Puzzle 将相同的算术机会用于 **MXFP4/NVFP4/HiF4 共用的 E Group**，同时在基础组和 QE 组跨格式复用乘法资源。[上游改动提交](https://github.com/vortexgpgpu/vortex/commit/9e37a49d94d03c0181c7e517cfd8808350fbe367) · [新版整数规约与按槽缩放](https://github.com/vortexgpgpu/vortex/blob/ff26417eceee00ce8847bf25ca1996df52b33137/hw/rtl/tcu/tfr/VX_tcu_tfr_mul_f4.sv#L282-L418)

**DP-Puzzle 的具体优化。** MXFP4 与 NVFP4 共享 E2M1 幅值解码，以 $p_i=2x_i$ 表示每个有符号元素，元素乘积共享 $2^{-2}$ 位权。HiF4 将 $e_1$ 折入元素幅值，在八项 Lane 和之后施加该 Lane 共用的 $e_{2,A}+e_{2,B}$，再把两个 Lane 合至同一 Group。E16 先形成窄有符号组和，再对 NVFP4/HiF4 的组幅值做一次 14×8 尺度系数乘法。22 位结果做前导零检测，随后补结构零进入公共组接口。MXFP4 的 E8M0 只改变指数，幅值直接旁路系数乘法。[FP4 解码](../../src/verilog/unpack/dp_decode_e_nibble.v#L18) · [HiF4 Lane 坐标融合](../../src/verilog/lane/dp_lane_e.v#L128) · [E16 缩放与前导零检测](../../src/verilog/group/dp_group_e.v#L209)

例如，四个 E2M1 元素积为 $3,-4.5,3,1$，共享的两侧块尺度乘积为 $1.5\times 1.25=1.875$。在实数算术中，逐项乘 $1.875$ 再相加，与先求和得 $2.5$ 再做一次尺度乘法，均得到 $4.6875$。成立条件是项共享同一尺度，内部定点位宽能容纳组和及系数积。这个例子解释的是缩放乘法的调用粒度，综合后面积还取决于乘法位宽、打包、寄存和门控。DP-Puzzle 的已测乘法前端比较未将这项优化计入面积差。[乘法实验范围](../../lab/mul_compare/records/dc_area_20261202.md)

## 4. 公共后端如何接住这些前端

Ten-Four v3 的差分矩阵是比较和差值生成合并的方案。MiniFloats 对两个积和一个累加值做指数排序，并为最大两项恰好相消保留较小项。DP-Puzzle 选择在 **T/H/Q 组内先对齐乘积，各组局部规约和缩放后再同 `C` 求公共指数**。E 组内已经是窄定点规约。输出两种指数使公共后端能接原始组幅值，前导零只参与比较键计算。若组幅值容器指数为 5，前导零数为 3，则以 2 竞选；若全局最大指数为 4，该组在 S6 将原幅值左移 1 位。这样一次移位同时完成按照公共坐标重新定位与利用低位窗口。当前 S6 用参与掩码和二叉树，S7 用 CSA 和一个末端 CPA 合并，S8 完成 FP32 最近偶数舍入。融合、一轮末端舍入和 MAX 树都有前例，可主张的是**组接口、尺度施加位置与末端融合如何共同支撑不同配比**。[组比较键 RTL](../../src/verilog/group/dp_group.v#L356) · [S6 对齐 RTL](../../src/verilog/top/common/dp_global_align.v#L57) · [S7 规约 RTL](../../src/verilog/top/dp_top.v#L583) · [MiniFloats §4.2](https://doi.org/10.3929/ethz-b-000667948)

这里的代价是 Group 增加后，S6 的指数比较、对齐端口和广播扇出，以及 S7 的规约资源也会增加。另外，融合保留一次最终 FP32 舍入，组内和全局仍受有限对齐窗口约束。速度取舍要看同工况的时序路径，强相消输入的精度取舍要看独立数值对照。当前 A/B 要求使用同一格式，浮点输出以 FP32 为目标，因而也没有覆盖所有混合操作数、通用 FMA 或随机舍入场景。[输入格式合同](../../src/verilog/top/dp_top.v#L108) · [全局对齐与尾级合同](../../src/spec/dp/dptop/pipeline-and-backend.md)

## 用于答辩的贡献表述

> 我们研究的是多精度峰值算力如何在一个 DP 中配出来。已有实现分别展示了融合点积、可分区 FMA 和宽化短点积。在这些思路上，我们把跨格式的乘法复用、按尺度语义专用化的计算组和公共融合后端组合成统一参数化结构。固定高精度通路后，FP8 与 FP4 可以独立扩展，也可以共用 QE 组联合扩展。现有实验分别给出了乘法前端的等合同面积结果，以及多种实际配比的综合面积和负载功耗。

**表述范围。** 以原论文的公开配置为准，可指出 TransDot FCCM 版和 MiniFloats wDotp 的格式与尺度边界。TransDot 项目后续公开了含 BF16、FP8 E5M2 和整数模式的配置，同作者 MFSA 也支持块缩放、NVFP4，并讨论将 MXFP6 重编码为 MXFP8。结合新版 Vortex 的整数域规约，论文贡献应落在**当前实现展示的原生格式组合、跨类别复用和可独立选择的 H/Q/E 峰值**，每项优势使用对应的 RTL 或实验边界表述。[TransDot 后续源码说明](https://github.com/pncel/TransDot#area-vs-enabled-format-subset) · [MFSA §II-C、§VI-A](https://arxiv.org/html/2610.19645v1) · [DP-Puzzle 已测 14 配比](../../hw/lab/dp_ratios_1ghz/2026-12-04-v1/data.csv)
