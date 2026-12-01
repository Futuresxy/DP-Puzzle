# T1H2Q4E8 乘法器面积对照

比较两个组合顶层。两者一次接收同一种格式的 32 位 A/B 输入，一次输出该模式的全部元素乘积。`T1H2Q4E8` 表示每次请求分别产生 1/2/4/8 个 T/H/Q/E 乘积，INT8 产生 4 个独立乘积。比较边界包含**元素乘法、格式选择、FP4 转换、INT8 符号转换和乘积路由**。浮点符号、特殊值、块 scale、跨元素指数对齐、求和和流水寄存器在此边界之外。

## 两种结构

| 顶层 | 组织 | 展开前的乘法叶 |
| --- | --- | --- |
| `dp_mul_compare_dp` | 直接实例化现用 `dp_mantissa_bank` 和两份 `dp_mul_unit`。同一组乘法叶按精度重接输入，高精度部分积或第二路 INT8 用加法重构。FP4 先将元素指数折入 4 位幅值。INT8 先取绝对值，乘积端恢复符号。 | 每组 `8×8 / 8×4 / 4×8 / 4×4` 各一个，共 8 个无符号乘法叶 |
| `dp_mul_compare_tfr` | T/H 共享宽银行，MXFP8、MXFP4、NVFP4、INT8 各有一条独立路径，乘积端按格式选择。浮点直接使用 Vortex 的 `VX_tcu_tfr_wmul`，INT8 采用原生有符号乘法。 | `2×(11×11)`、`4×(4×4)`、MX/NV 各 `8×(2×2)`、`4×(signed 9×9)`，共 26 个 RTL 实例 |

TFR 固定自 Vortex `d6e0c68bd846d1bb7f79bd3139fdf44e7473cb82`。实验将源代码的各组原生并行度换算到一个 T1H2Q4E8 lane。同一 Vortex 配置可开启这些格式；其默认配置的启用宏与本实验的模式集合独立。具体对照如下。

- T/H 侧保留源设计的 `11×11`。BF16 在输入低补 3 位，公共输出端去掉乘积的 6 个结构低零。TF32 只使用第一路。[TFR f16](https://github.com/vortexgpgpu/vortex/blob/d6e0c68bd846d1bb7f79bd3139fdf44e7473cb82/hw/rtl/tcu/tfr/VX_tcu_tfr_mul_f16.sv#L120)
- Q 侧保留两组 `LANES=2, N=4`。在 `USE_DSP=0` 下，每路各有一个 `4×4`，两个 Q 子型共享这些叶。[TFR f8](https://github.com/vortexgpgpu/vortex/blob/d6e0c68bd846d1bb7f79bd3139fdf44e7473cb82/hw/rtl/tcu/tfr/VX_tcu_tfr_mul_f8.sv#L243)
- MXFP4 和 NVFP4 按源码实例化成两条独立分支。每条分支分离 E2M1 的 2 位尾数和元素指数，适配端再根据指数把未缩放的积重构成 I6F2。原 NVFP4 还包含 scale 系数相乘和逐项缩放，属于本实验边界以外。两个未缩放分支的逻辑相同，平坦综合可以合并它们，RTL 实例数只表示源码组织。[TFR MXFP4](https://github.com/vortexgpgpu/vortex/blob/d6e0c68bd846d1bb7f79bd3139fdf44e7473cb82/hw/rtl/tcu/tfr/VX_tcu_tfr_mul_f4.sv#L70) · [TFR NVFP4](https://github.com/vortexgpgpu/vortex/blob/d6e0c68bd846d1bb7f79bd3139fdf44e7473cb82/hw/rtl/tcu/tfr/VX_tcu_tfr_mul_f4.sv#L270)
- INT8 取原 `g_lut.g_i8` 中有符号模式对应的逻辑，两侧各复制符号为 9 位，然后执行有符号 `*`。输出适配取精确的低 16 位。当前接口固定为有符号 INT8，综合可识别输入的符号扩展。[TFR INT8](https://github.com/vortexgpgpu/vortex/blob/d6e0c68bd846d1bb7f79bd3139fdf44e7473cb82/hw/rtl/tcu/tfr/VX_tcu_tfr_mul_int.sv#L175)
- 浮点使用原 `VX_tcu_tfr_wmul`，设 `USE_DSP=0`、`OUT_REG=0`。`ASIC` 宏令原 `VX_wallace_mul` 使用部分积、CSA 压缩及 Kogge–Stone CPA。`VX_define.vh` 的适配只接入上游平台宏。冻结时直接读取固定 Git 提交中的 Vortex RTL，不改写压缩器或加法器内容。[TFR 乘法分派](https://github.com/vortexgpgpu/vortex/blob/d6e0c68bd846d1bb7f79bd3139fdf44e7473cb82/hw/rtl/tcu/tfr/VX_tcu_tfr_wmul.sv#L56) · [ASIC 平台宏](https://github.com/vortexgpgpu/vortex/blob/d6e0c68bd846d1bb7f79bd3139fdf44e7473cb82/hw/rtl/VX_platform.vh#L196)

## 共用端口合同

`in_datatype` 使用项目的 `DP_DT_*` 枚举。`in_a_payload` 和 `in_b_payload` 按下表打包，首项位于低位。T/H/Q 的有效字段对应生产乘法器的输入。FP4 保留未折叠的三位 E2M1 数值字段，INT8 直接接收有符号数据，让两个探针各自做本地转换。

| 模式 | 数据类型编码 | 输入有效字段，按元素顺序 | 乘积数与有效格式 |
| --- | ---: | --- | --- |
| TF32 | 0 | `[10:0]` | 1 × U22，I2F20 |
| FP16 | 1 | `[10:0]`、`[26:16]` | 2 × U22，I2F20 |
| BF16 | 2 | `[7:0]`、`[23:16]` | 2 × U16，I2F14 |
| MXFP8 E4M3 / E5M2 | 3 / 4 | `[3:0]`、`[7:4]`、`[19:16]`、`[23:20]` | 4 × U8，I2F6 |
| MXFP4 / NVFP4 | 7 / 8 | 每个 nibble 的低 3 位 | 8 × U8，I6F2 |
| INT8 | 10 | 连续四个 byte 的有符号二补码 | 4 × S16，二补码 |

`out_p0`、`out_p1`、`out_p2`、`out_p3` 分别为 22、22、16、16 位。`out_e_hi` 由低至高包含元素 4–7 的四个 8 位积。有效积高位补零至端口宽度。INT8 的 `out_p0[15:0]`、`out_p1[15:0]` 和 `out_p2`、`out_p3` 各表示完整 16 位二补码。不用的输出槽为零，关闭使能 `in_enable=0` 或其余 datatype 也输出全零。

## 冻结与验证

从仓库根目录执行以下命令。脚本以 Verilator 分别编译两个冻结顶层，并用同一批向量比对全部 108 个输出位。期望结果由 Python 整数乘法产生。数据包含固定随机种子、T/H 边界值、四个 INT8 槽的全部 256 × 256 有符号输入对、每个 FP4 槽的全部编码对、两个 FP8 子型、无效精度和关闭使能。无关输入位带随机扰动。默认从 `../vortex` 读固定上游提交，可用 `--vortex-root` 指定其它本地检出目录。

```bash
python3 lab/mul_compare/prepare.py --vortex-root ../vortex
```

在 `hw/rtl/Lab_mul_compare_<dp|tfr>_<指纹>/` 查看顶层、`files.f` 和 `manifest.json`。`files.f` 使用相对路径，从该快照目录读取，`src/` 加入 include 路径。`manifest.json` 固定源目录指纹和实际验证回执。同一次重放的输入、日志、校验和及模式覆盖位于 `test/runs/mul_compare/<run-id>/`。

2026-12-01 的冻结批次为 `Lab_mul_compare_dp_b6cfcf8f4d7c1c4d` 和 `Lab_mul_compare_tfr_74d6da69a1745d97`，两者各通过 Verilator 5.034 的 98,816 笔结果检查。TFR 编译日志保留源版 CSA/CPA 的 `UNOPTFLAT` 提示。另核对了 TFR 展开出的 Wallace 实例为 2 个 `11×11`、4 个 `4×4` 和 16 个 `2×2`。验证回执为 `test/runs/mul_compare/20261201T152609236580Z/verification.json`，上游文件清单和版本载于 [Vortex 依赖记录](../../dependencies/vortex_tfr_arithmetic.json)。

## 同工况 DC 比较

两份快照各用独立 DC run，保持相同的 DC 版本、N12 TT / 0.7 V / 85°C 标准单元库、VT 策略、层级策略与编译指令。TFR 的 `.sv` 源需要 `analyze -format sverilog -define ASIC`。推荐对两边同样执行 `compile_ultra -ungroup_all`，避免探针包装层级影响比较。所有 datatype、enable 和 A/B 引脚都保持动态。导入前核对两份 manifest 的 `passed` 状态、验证回执和 RTL 指纹。结果比较的是两种乘法组织及各自乘法叶实现的合计成本，格式转换计入探针面积。

两个顶层都是组合电路，使用本目录的 `dc_constraints.tcl`。共同的端到端预算为 1.0 ns，输入 transition 为 0.10 ns，输出负载为 0.01 pF。报告总映射面积、最差输入到输出 delay/slack 以及 `check_design` 结果。如果有一方超过时延预算，记录实际 slack，再在相同预算点比较，两方结果均需标明约束是否通过。乘法叶的结构数量只用于解释数据通路，面积以下一次 DC 映射为准。
