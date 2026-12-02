> 功能：汇总四类 Lane 的能力边界、微架构对比与裁剪设计原则；范围：S1–S4 Lane 层（Full / QE / Q / E）；版本：v2.0；修改时间：2026-12-02 10:08:00 +08:00；对应代码：[dp_lane.v](../../../verilog/lane/dp_lane.v)、[dp_lane_qe.v](../../../verilog/lane/dp_lane_qe.v)、[dp_lane_q.v](../../../verilog/lane/dp_lane_q.v)、[dp_lane_e.v](../../../verilog/lane/dp_lane_e.v)。

# Lane 层微架构总览（S1–S4）

Lane 是点积计算的最小多精度执行单元，每个 Lane 固定接收 **32-bit `in_a` 与 32-bit `in_b`**（对应 `T1 / H2 / Q4 / E8` 元素并行度），内部完成解包（Unpack）、乘积生成（Product Generation）、局部对齐（Local Alignment）与 Lane 内求和（Lane SOP）。

## 1. 四类 Lane 能力与电路裁剪横向对比

为了在扩展低精度算力配比（如 `E96 / E128 / E256`、`Q64 / Q128`）时**不复制昂贵的 FP16/TF32 宽乘法器与宽移位器**，v2.0 在统一基础解包/算术原语之上派生出四类严格等价的 Lane：

| Lane 类型 | 支持格式 | 乘法器核心 | 指数 `MAX` 与局部移位 | 流水出口 | 核心优化与裁剪收益 | 详细文档 |
|---|---|---|---|---|---|---|
| **Full (`dp_lane`)** | T/H/Q/E/INT8（11 种） | 2 × `dp_mul_unit`（`11×11` 分裂复用） | 9-bit 指数 `MAX` + 4 路异构局部对齐（`THQ/HQ/Q`）+ E/INT8 旁路 | S4 `30b` TC | 一套乘法/移位硬件覆盖全格式，E 与 INT8 旁路宽移位器 | [dp_lane_full.md](dp_lane_full.md) |
| **QE (`dp_lane_qe`)** | Q/E（7 种） | 8 × `4×4` 无符号乘法（`dp_qe_product_bank`） | 6-bit Q 指数 `MAX` + 4 路 `IN_W=8` 窄右移；E 旁路移位 | S4 `30b` TC | 砍掉 `11×11` 乘法、T/H/INT8 解码与 22-bit 宽移位器 | [dp_lane_qe.md](dp_lane_qe.md) |
| **Q (`dp_lane_q`)** | Q（4 种） | 4 × `4×4` 无符号乘法 | 6-bit Q 指数 `MAX` + 4 路 `IN_W=8` 窄右移 | S4 `30b` TC | 仅保留 4 路 4×4 乘法与 Q 解包，零 FP4/HiF4 开销 | [dp_lane_q.md](dp_lane_q.md) |
| **E (`dp_lane_e`)** | E（3 种） | 8 × `4×4` 无符号乘法 | **无指数 `MAX`、无宽移位器**（Pair 合并 + 3-way `e2` 拼接） | **S3 `14b` TC** | 极窄数据通路，S3 提前完成 `e2` 融合，面积与功耗最低 | [dp_lane_e.md](dp_lane_e.md) |

## 2. S1–S4 分级电路设计文档索引（Full 架构 + QE/Q/E 裁剪）

按流水级直接阅读即可掌握全部 Lane 硬件电路，无需逐行翻看 RTL：

| 流水级 / 专题 | 文档入口 | 核心内容 |
|---|---|---|
| **S1 解包与预配对** | [unpack/unpack.md](unpack/unpack.md) | 2-Atom 统一解包、3 类解码原语、Pre-S1 预配对、S1 寄存布局与 QE/Q/E 裁剪 |
| **S1–S8 特殊值归约** | [special/special.md](special/special.md) | `NaN / ±Inf / ±0` 判定与钳位、2-bit 封闭 OR 归约（`0×±Inf`、`+Inf+(-Inf)`） |
| **S2 乘法、指数与 MAX** | [mul/mul.md](mul/mul.md) | 2×`dp_mul_unit` 8 叶单元复用总表、`dp_exponent_bank`、4-way MAX、粗粒度 S2 寄存器桶与 QE/Q/E 裁剪 |
| **S3 局部对齐与旁路** | [shift/shift.md](shift/shift.md) | 异构 `IN_W=22/8` 移位器、FP4 8→4 融合 Pair、INT8 旁路、1 级 XOR 反码与 QE/Q/E 裁剪 |
| **S4 CSA 求和树与移位** | [csa_add/csa_add.md](csa_add/csa_add.md) | 扁平 `4:2+3:2 CSA + 唯一 CPA`、0/1/2b 统一坐标左移（含 HiF4 `e2` 融合）与 QE/Q/E 裁剪 |

## 3. 共同设计原则

1. **数值逐比特等价（Bit-Exact Equivalence）**：在同一格式下，专用 Lane（`QE / Q / E`）经所属 Group 输出的 S5 令牌与全精度 `dp_lane + dp_group` **100% 逐比特等价**。
2. **S3 反码延迟加一（Delayed Ones'-Complement Negation）**：在 S3 移位后，负数项仅经过 1 级 XOR 按位取反，所有补码 `+1` 汇总为 3-bit `cin_sum` 送入 S4 扁平 CSA 树吸收，彻底移除 S3 的 28-bit 进位链。
3. **E 类无宽移位旁路（FP4 Shifter Bypass）**：所有含 E 能力的 Lane 均将 8 个 FP4 乘积两两合并为 4 个 10-bit Pair，再直接进入高位窄求和树，彻底绕开跨 Lane 指数 `MAX` 与 `LOCAL_W` 桶形移位器。
4. **粗粒度精度门控（Coarse-Grained Precision Gating）**：按自然精度档位将同使能 FF 打包为 12–38 FF 粗粒度 ICG 桶，兼顾低精度节能、N12 ICG 扇出效率与 RTL 可读性。
