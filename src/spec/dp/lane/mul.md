> 功能：定义 Lane S2 乘法资源与格式路由；范围：Full 的宽乘法、窄乘法及专用 Lane 实现；版本：v2.0.1；修改时间：2026-12-02 22:41:56 +08:00；对应代码：[dp_mantissa_bank.v](../../../verilog/lane/dp_mantissa_bank.v)、[dp_mul_unit.v](../../../verilog/lane/dp_mul_unit.v)、[dp_mul_unsigned.v](../../../verilog/arithmetic/dp_mul_unsigned.v)。

# S2 尾数乘法

全精度 Lane 的两个乘法单元分别接收 16 位 Atom 0 和 Atom 1。每单元含一个 11×11 乘法器、一个 8×8 整数奇项乘法器和四个 4×4 乘法器。宽乘法器将部分积压缩为两行，再以分组超前进位求值，S1 寄存的格式使能负责隔离未使用的乘法器。

| 精度 | 每个乘法单元的活动资源 | Lane 输出 |
| --- | --- | --- |
| TF32 | 仅 Atom 0 的 11×11 | 22 位 `out_p0` |
| FP16 | 两个 Atom 各一个 11×11 | 22 位 `out_p0`、`out_p1` |
| BF16 | 11×11 的低 8 位，两侧高 3 位清零 | `out_p0`、`out_p1` 的低 16 位 |
| MXFP8/MXFP6 | 每 Atom 的前两个 4×4 | `out_p0..p3` 的低 8 位 |
| INT8 | 11×11 的低 8 位计算偶项，独立 8×8 计算奇项 | `out_p0..p3` 的低 15 位，可表示 `128×128` |
| MXFP4/NVFP4/HiF4 | 每 Atom 的四个 4×4 | Atom 0 放入 `out_p0..p3` 的低 8 位，Atom 1 拼接为 `out_e_hi` |

TF32/FP16 的乘积在一个压缩树内完成。INT8 奇项也走单独乘法，避免两条路径的分块乘积重组。QE、Q、E 专用 Lane 分别使用 8、4、8 个 4×4 乘法器。E 专用 Lane 在 S2 将带符号乘积两两融合。S2 指数候选、压缩输出与精度门控见 [S2 流水与寄存器](mul/mul.md)。
