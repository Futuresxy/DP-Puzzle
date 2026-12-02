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

## 2. 共同设计原则

1. **数值逐比特等价（Bit-Exact Equivalence）**：在同一格式下，专用 Lane（`QE / Q / E`）经所属 Group 输出的 S5 令牌与全精度 `dp_lane + dp_group` **100% 逐比特等价**。
2. **S3 反码延迟加一（Delayed Ones'-Complement Negation）**：在 S3 移位后，负数项仅经过 1 级 XOR 按位取反，所有补码 `+1` 汇总为 3-bit `cin_sum` 送入 S4 扁平 CSA 树吸收，彻底移除 S3 的 28-bit 进位链。
3. **E 类无宽移位旁路（FP4 Shifter Bypass）**：所有含 E 能力的 Lane 均将 8 个 FP4 乘积两两合并为 4 个 10-bit Pair，再直接进入高位窄求和树，彻底绕开跨 Lane 指数 `MAX` 与 `LOCAL_W` 桶形移位器。
4. **细粒度精度门控（Precision Gating）**：低精度模式下关闭未使用的低位触发器使能并在读侧置零，避免高位/低位无效翻转。
5. **Pre-S1 特殊值配对归约**：所有 `NaN / ±Inf / ±0` 分类、指数/尾数钳位以及 `0 × ±Inf`、`+Inf + (-Inf)` 2-bit 闭环归约，详见 [special.md](special.md)。
6. **S2 完整 Lane 乘法器复用**：全精度 2 组 `dp_mul_unit`（8 个物理叶单元）按 11 种精度的复用映射与专用 Lane 裁剪对照，详见 [mul.md](mul.md)。
