> 功能：定义 Q4E8 混合 lane v2.0 4 路指数/MAX 裁剪、S3→S4 CSA 延迟反码与全级 Q/E 互斥门控；范围：Q32E64 及混合 DP 的 QE 前端；版本：v2.0；修改时间：2026-12-02 02:26:00 +0800；对应代码：[dp_lane_qe.v](../../../verilog/lane/dp_lane_qe.v)、[dp_qe_product_bank.v](../../../verilog/lane/dp_qe_product_bank.v)、[dp_lane_unpack.v](../../../verilog/unpack/dp_lane_unpack.v)、[dp_lane_align.v](../../../verilog/lane/dp_lane_align.v)。

# Q4E8 专用 lane（v2.0）

支持 4 种 Q 格式（MXFP8/6）与 3 种 E 格式（MXFP4/NVFP4/HiF4），静态裁除 T / H / INT8。

`v1.9 → v2.0`：~~`ARCHITECTURE_V19` 兼容开关、独立旧解包 `dp_lane_unpack_qe`、8 路 6b 指数加法器 + 48b `r2_q_exponents`（24 个死 FF）、8 路 `dp_max_tree`、死 `r3_group_anchor -> out_anchor`（12 FF）、S3 4×29b 补码增一器、S4 3-CPA 树与可变 `<<` 移位器~~ → 锁定 `LOCAL_W=27`；复用 `dp_lane_unpack(QE_ONLY=1)` 统一两层解包；`dp_qe_product_bank` 缩为 **4 路 Q 指数加法器 + 1 个 2 门 HiF4 `e2` 半加器**；Lane MAX 树 **`N=8 → N=4`**（-57% 比较器）；复用 `dp_lane_align(QE_ONLY=1)` 专用 `IN_W=8` 移位器、单 10b FP4 融合加减器与 S3 纯 XOR 反码；S4 扁平 `4:2+3:2 CSA` + 唯一 30b CPA + 3 路常量拼接左移 MUX；全级补齐 Q/E 互斥门控并消除 36 个死 FF/lane。

## 1. 专用解包、乘法与指数裁剪

- **S1 解包**：例化 [dp_lane_unpack.v](../../../verilog/unpack/dp_lane_unpack.v)（`QE_ONLY=1, PRECISION_GATING=1`），由综合静态裁剪 T/H/INT8 积木，复用 `dp_decode_q_byte` 与 `dp_decode_e_nibble`。
- **S2 乘法与指数（[dp_qe_product_bank.v](../../../verilog/lane/dp_qe_product_bank.v)）**：
  - 8× unsigned 4×4 乘法器（Q 仅启用槽 `0..3`，隔离 `4..7`；E 全部启用）；
  - 仅 4 路 U5+U5=U6 Q 指数加法器（E 模式输入钳零隔离），彻底删除原 E 高 4 槽死加法器；
  - 独立 2 门半加器算 HiF4 `e2_a + e2_b`（仅 HiF4 使能）；
  - Lane MAX 树缩至 **`N = 4`**（3 个比较器，E 模式 `active = 0`）。

## 2. S1–S4 流水、位宽与 Q/E 互斥门控

默认 `LOCAL_W = 27`，`LEAF_W = 28`，`LANE_SOP_W = 30`（`P = 25`，`E_LEAF_W = 12`，`E_LEAF_PAD = 16`）。

| 阶段 | Q 模式 | E 模式 | 精细时钟门控策略 |
| --- | --- | --- | --- |
| **S1** | 4× `dp_decode_q_byte` + 预配对 | 8× `dp_decode_e_nibble` + 预配对 | `dp_lane_unpack(QE_ONLY=1)` 分段门控（E 关 Q 指数与特殊位） |
| **S2** | 4× 4×4 乘 + 4× U6 指数 + 4 路 MAX | 8× 4×4 乘 + 2 门 HiF4 `e2` | Q 关高 4 路乘积与符号（36 FF）；E 关 Q 指数/active/anchor/special（38 FF）；`e2` 仅 HiF4 开 |
| **S3** | `dp_lane_align(QE_ONLY=1)`：`IN_W=8` RTZ + XOR 反码 + `cin_sum` | 单 10b 融合 `±a ± b` 成对求和，静态落位高 12b | E 关低 16b 叶子（4×16=64 FF）、`cin_sum` 与 special（7 FF）；`e2` 仅 HiF4 开 |
| **S4** | `4:2+3:2 CSA` 吸收 `cin_sum` + 唯一 30b CPA | 同 CSA/CPA + 3 路常量拼接左移（0/1/2 位） | E 关 `out_sop` 低 16b 恒零位与 `out_special`（20 FF）；移除死 `out_anchor` |

S4 输出接口与 `dp_lane` / `dp_lane_q` 统一为 `{out_valid, out_sop, out_special, out_all_negative}`。

## 3. 验证状态

- Verilator 5.050 `-Wall` lint：0 error / 0 warning（含 `dp_group_qe` 与 `dp_top_q32e64`）。
- 70,000 周期混合随机/边界等价仿真：经由 `dp_group_qe` 对照 `dp_group` v2.0，65,562 笔 Q+E 混切请求 **100% bit-exact（0 mismatch）**。
