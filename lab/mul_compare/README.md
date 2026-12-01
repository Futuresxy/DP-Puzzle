# T1H2Q4E8 乘法器面积对照

比较两个组合 Verilog-2005 顶层。两者一次接收同一种格式的 32 位 A/B 输入，一次输出该模式的全部元素乘积。`T1H2Q4E8` 表示每次请求分别产生 1/2/4/8 个 T/H/Q/E 乘积，INT8 产生 4 个独立乘积。比较边界是**元素幅值乘法、各方案的输入选择、FP4 编码转换和乘积路由**。元素符号和特殊值由外围逻辑处理，块 scale、指数对齐、求和和流水寄存器在此边界之外。

## 两种结构

| 顶层 | 组织 | 展开前的乘法叶 |
| --- | --- | --- |
| `dp_mul_compare_dp` | 直接实例化现用 `dp_mantissa_bank` 和两份 `dp_mul_unit`。同一组乘法叶按精度重接输入，高精度部分积或第二路 INT8 用加法重构。FP4 先将元素指数折入 4 位幅值。 | 每组 `8×8 / 8×4 / 4×8 / 4×4` 各一个，共 8 个叶 |
| `dp_mul_compare_tfr` | 按 TFR 的格式族划分银行。TF32/FP16/BF16 共享宽银行，MXFP8、FP4、INT8 各有独立银行。FP4 保留 `2×2` 尾数乘法和独立元素指数，然后重构统一的幅值积。 | `2×(11×11)`、`4×(4×4)`、`8×(2×2)`、`4×(8×8)`，共 18 个叶 |

TFR 对照以 Vortex `d6e0c68bd846d1bb7f79bd3139fdf44e7473cb82` 的 ASIC 路径为参考。Vortex `shared_mul` 分别实例化 f16、f8、f4、int 子模块。原 TFR RTL 的 MX/NV FP4 分支各自处理尺度和指数。本探针在未缩放元素积的比较边界内共享二者相同的 E2M1 计算。BF16 按 TFR 的方式低补 3 位进入 `11×11` 银行，再按公共接口去掉乘积的 6 个结构低零。INT8 采用两边共用的符号外置、8 位幅值接口，覆盖 `abs(-128)=128`。两个探针的乘法叶都实例化 `dp_mul_unsigned`，由 DC 推断 `*`。原 TFR 的 `VX_wallace_mul` 和 FPGA DSP packing 不属于本轮对照范围。[TFR 顶层乘法路径](https://github.com/vortexgpgpu/vortex/blob/d6e0c68bd846d1bb7f79bd3139fdf44e7473cb82/hw/rtl/tcu/tfr/VX_tcu_tfr_shared_mul.sv) · [TFR FP4](https://github.com/vortexgpgpu/vortex/blob/d6e0c68bd846d1bb7f79bd3139fdf44e7473cb82/hw/rtl/tcu/tfr/VX_tcu_tfr_mul_f4.sv) · [TFR 乘法叶](https://github.com/vortexgpgpu/vortex/blob/d6e0c68bd846d1bb7f79bd3139fdf44e7473cb82/hw/rtl/tcu/tfr/VX_tcu_tfr_wmul.sv)

## 共用端口合同

`in_datatype` 使用项目的 `DP_DT_*` 枚举。`in_a_payload` 和 `in_b_payload` 按下表打包，首项位于低位。T/H/Q/INT8 的有效字段对应生产乘法器的输入，FP4 保留未折叠的三位原始 E2M1 数值字段，让两个探针各自做本地转换。

| 模式 | 数据类型编码 | 输入有效字段，按元素顺序 | 乘积数与有效格式 |
| --- | ---: | --- | --- |
| TF32 | 0 | `[10:0]` | 1 × U22，I2F20 |
| FP16 | 1 | `[10:0]`、`[26:16]` | 2 × U22，I2F20 |
| BF16 | 2 | `[7:0]`、`[23:16]` | 2 × U16，I2F14 |
| MXFP8 E4M3 / E5M2 | 3 / 4 | `[3:0]`、`[7:4]`、`[19:16]`、`[23:20]` | 4 × U8，I2F6 |
| MXFP4 / NVFP4 | 7 / 8 | 每个 nibble 的低 3 位 | 8 × U8，I6F2 |
| INT8 | 10 | 连续四个 byte 的无符号幅值 | 4 × U16，I16F0 |

`out_p0`、`out_p1`、`out_p2`、`out_p3` 分别为 22、22、16、16 位。`out_e_hi` 由低至高包含元素 4–7 的四个 8 位积。有效积高位补零至端口宽度。不用的输出槽为零，关闭使能 `in_enable=0` 或其余 datatype 也输出全零。

## 冻结与验证

从仓库根目录执行以下命令。脚本以 Icarus Verilog 分别编译两个冻结顶层，并用同一批向量比对全部 108 个输出位。期望结果由 Python 整数乘法产生。数据包含固定随机种子、T/H 边界值、四个 INT8 槽的全部 0–128 幅值对、每个 FP4 槽的全部编码对、两个 FP8 子型、无效精度和关闭使能。无关输入位带随机扰动。

```bash
python3 lab/mul_compare/prepare.py
```

在 `hw/rtl/Lab_mul_compare_<dp|tfr>_<指纹>/` 查看顶层、`files.f` 和 `manifest.json`。`files.f` 使用相对路径，从该快照目录读取，`src/` 加入 include 路径。`manifest.json` 固定源目录指纹和实际验证回执。同一次重放的输入、日志、校验和及模式覆盖位于 `test/runs/mul_compare/<run-id>/`。

2026-12-01 已验证 `Lab_mul_compare_dp_f0ccc59de079276d` 和 `Lab_mul_compare_tfr_e0a84f61f8305e1c`。两者各通过 49,921 笔 Icarus 仿真，并通过 Verilator 5.034 lint。运行回执为 `test/runs/mul_compare/20261201T143713547079Z/verification.json`。

## 同工况 DC 比较

两份快照各用独立 DC run，保持相同的 DC 版本、N12 TT / 0.7 V / 85°C 标准单元库、VT 策略、层级策略与编译指令。推荐对两边同样执行 `compile_ultra -ungroup_all`，避免探针包装层级影响比较。所有 datatype、enable 和 A/B 引脚都保持动态。导入前核对两份 manifest 的 `passed` 状态、验证回执和 RTL 指纹。

两个顶层都是组合电路，使用本目录的 `dc_constraints.tcl`。共同的端到端预算为 1.0 ns，输入 transition 为 0.10 ns，输出负载为 0.01 pF。报告总映射面积、最差输入到输出 delay/slack 以及 `check_design` 结果。如果有一方超过时延预算，记录实际 slack，再在相同预算点比较，两方结果均需标明约束是否通过。乘法叶的结构数量只用于解释数据通路，面积以下一次 DC 映射为准。
