> 功能：详述 Lane S1 级统一解包、格式解码、预配对与 S1 寄存器边界电路架构；范围：Full 全精度解包（`dp_lane_unpack`）及 QE/Q/E 三类专用化裁剪对照；版本：v2.0；修改时间：2026-12-02 14:30:00 +08:00；对应代码：[dp_lane_unpack.v](../../../../verilog/unpack/dp_lane_unpack.v)、[dp_decode_th_int.v](../../../../verilog/unpack/dp_decode_th_int.v)、[dp_decode_q_byte.v](../../../../verilog/unpack/dp_decode_q_byte.v)、[dp_decode_e_nibble.v](../../../../verilog/unpack/dp_decode_e_nibble.v)、[dp_lane_unpack_q.v](../../../../verilog/unpack/dp_lane_unpack_q.v)、[dp_lane_unpack_e.v](../../../../verilog/unpack/dp_lane_unpack_e.v)。

# Lane S1 解包架构（Unpack & Pre-Pairing）

S1 是每个 Lane 的第一级流水，负责将 32-bit 原始打包输入 `in_a`、`in_b`（及 HiF4 共享指数 `in_e1_*`、`in_e2_*`）按当前精度格式解码为**无符号定标尾数/幅值**、**统一偏移指数**、**配对后的乘积符号**、**有效位 `active`** 与 **2-bit 特殊值汇总**，并在 S0→S1 寄存器边界完成寄存。

---

## 1. Full 全精度解包电路（`dp_lane_unpack`, `QE_ONLY=0`）

### 1.1 两层架构与数据流

[dp_lane_unpack.v](../../../../verilog/unpack/dp_lane_unpack.v) 将 32-bit Lane 划分为 **2 个对称的 16-bit Atom**（`Atom 0: [15:0]`、`Atom 1: [31:16]`），每个 Atom 内部对 `A / B` 各自并行实例化 3 类纯组合解码原语，并在进 S1 寄存器**之前**完成 A/B 配对：

```text
in_a[31:0], in_b[31:0], in_e1_a/b[1:0], in_e2_a/b
   │
   ├── Atom 0 [15:0] ──┬─▶ dp_decode_th_int   (TF32 / FP16 / BF16 / INT8×2)
   │                   ├─▶ dp_decode_q_byte×2 (MXFP8 / MXFP6 ×2)
   │                   └─▶ dp_decode_e_nibble×4 (MXFP4 / NVFP4 / HiF4 ×4)
   │                   └─▶ 格式选择 MUX ─▶ a/b_mantissas_d[0] (16b), a/b_exponents_d[0] (10b)
   │
   ├── Atom 1 [31:16] ─┬─▶ dp_decode_th_int   (FP16 / BF16 / INT8×2; TF32 下隔离)
   │                   ├─▶ dp_decode_q_byte×2 (MXFP8 / MXFP6 ×2)
   │                   └─▶ dp_decode_e_nibble×4 (MXFP4 / NVFP4 / HiF4 ×4)
   │                   └─▶ 格式选择 MUX ─▶ a/b_mantissas_d[1] (16b), a/b_exponents_d[1] (10b)
   │
   ▼  【Pre-S1 预配对】（在进寄存器前直接把 A/B 两路合为 1 路乘积级边带，省去一半符号与分类 FF）
   ├── product_negative_d[7:0] = element_used & (a_sign ^ b_sign)
   ├── product_active_d[3:0]   = element_used & (a_finite & b_finite)
   ├── special_d[1:0]          = {|neg_inf_or_nan, |pos_inf_or_nan}   // 2b 封闭编码，详见 ../special/special.md
   └── all_negative_d          = &(~element_used | product_negative_d)
   │
   ▼  【S0 → S1 精度门控寄存器边界】（A/B 同使能切片捆绑进共享 DFFE）
   out_a_mantissas[31:0], out_b_mantissas[31:0], out_a_exponents[19:0], out_b_exponents[19:0],
   out_product_negative[7:0], out_product_active[3:0], out_special[1:0], out_all_negative
```

### 1.2 三类底层纯组合解码原语

全仓四类 Lane（Full / QE / Q / E）全部直接复用这 3 个原语，确保数值语义**单一来源、零分叉**：

| 原语模块 | 负责格式 | 输入粒度 | 输出尾数/幅值（无符号 `U`） | 输出指数 | 关键数值处理 |
|---|---|---|---|---|---|
| [dp_decode_th_int.v](../../../../verilog/unpack/dp_decode_th_int.v) | TF32 / FP16 / BF16 / INT8 | 1×16b（TF32 拼 19b） | • TF32/FP16: `U11 (I1F10)`<br>• BF16: `U8 (I1F7)`<br>• INT8×2: `2×U8` 幅值 | • TF32/BF16: `U8` (bias 127)<br>• FP16: `U5` 零扩至 `U8` (bias 15)<br>• INT8: `0` | 次正规数隐含位清 0 且指数钳至 `1`；NaN/Inf/Zero 输出尾数清 0；INT8 负数取补码绝对值（`-128 -> 8'd128`） |
| [dp_decode_q_byte.v](../../../../verilog/unpack/dp_decode_q_byte.v) | MXFP8 (E4M3/E5M2)<br>MXFP6 (E3M2/E2M3) | 1×8b | 统一 `U4 (I1F3)`（E5M2/E3M2 尾数低位补 0） | 统一 `U5`（统一对齐到 bias=15：`E4M3 +8`, `E3M2 +12`, `E2M3 +14`） | 次正规数按有效指数 `1` 加偏移；E4M3 无 Inf、仅 `0x7F/0xFF` 为 NaN；MXFP6 无特殊值 |
| [dp_decode_e_nibble.v](../../../../verilog/unpack/dp_decode_e_nibble.v) | MXFP4 / NVFP4 / HiF4 | 1×4b + `e1` | • MXFP4/NVFP4: `U4 (I3F1)`<br>• HiF4: `U4 (I2F2)`（已吸收 `e1`） | 无单元素指数（HiF4 `e2` 经 Atom 0 指数位 `[0]` 旁路传递） | `E2M1` 4-bit 直接 LUT 解码为 `I3F1`；HiF4 内部将 `e1` 预移位融合进 `I2F2`，彻底省去单元素移位器 |

### 1.3 S1 紧致输出打包布局（每个 16-bit Atom）

为让 S2 乘法器与指数加法器以最少 MUX 取数，每个 Atom 的 16-bit 尾数与 10-bit 指数按固定偏移打包：

| 格式族 | `out_*_mantissas` 单 Atom `[15:0]` 布局 | `out_*_exponents` 单 Atom `[9:0]` 布局 |
|---|---|---|
| **TF32** | Atom 0: `{5'd0, mant[10:0]}`；Atom 1: 门控清 0 | Atom 0: `{2'd0, exp[7:0]}`；Atom 1: 门控清 0 |
| **FP16** | `{5'd0, mant[10:0]}` | `{2'd0, exp[7:0]}`（实际仅低 5b 非零） |
| **BF16** | `{8'd0, mant[7:0]}` | `{2'd0, exp[7:0]}` |
| **Q (FP8/FP6)** | `{8'd0, q_odd[3:0], q_even[3:0]}` | `{exp_odd[4:0], exp_even[4:0]}`（正好 10-bit 填满！） |
| **INT8** | `{int_odd[7:0], int_even[7:0]}` | 全部门控清 0 |
| **E (FP4)** | `{e3[3:0], e2[3:0], e1[3:0], e0[3:0]}` | Atom 0 `[0]` 存 HiF4 `in_e2_*`，其余门控清 0 |

### 1.4 S0→S1 寄存器边界与精度门控

- **尾数寄存器**（每 Atom `A+B` 共 32 FF，分 3 档门控）：
  - `[7:0]`（16 FF）：全格式开启（Atom 1 在 TF32 下关闭）；
  - `[10:8]`（6 FF）：仅 TF32 / FP16 / E / INT8 开启（BF16 / Q 下关闭）；
  - `[15:11]`（10 FF）：仅 E / INT8 开启（T / H / Q 下关闭）。
- **指数寄存器**（每 Atom `A+B` 共 20 FF）：INT8 与 E 模式下关闭（仅 Atom 0 bit `[0]` 为 HiF4 保留 2 FF 存 `e2_a/b`）；TF32 下关闭 Atom 1。
- **Pre-S1 配对边带**（共 15 FF）：`product_negative[7:0]` + `product_active[3:0]` + `all_negative`（13 FF 常开）+ `special[1:0]`（2 FF，仅含特殊值格式开启）。
- **为什么做 Pre-S1 预配对？** 若不提前配对，A/B 各自 8 个符号 + 8 个分类需要寄存 `2×(8+16) = 48 FF`；预配对后直接压到 **15 FF**，且把特殊值判定从 S2 关键路径彻底移走。

---

## 2. 专用化 Lane 的 S1 裁剪对照（QE / Q / E）

| 维度 | Full (`dp_lane_unpack`, `QE_ONLY=0`) | QE (`dp_lane_unpack`, `QE_ONLY=1`) | Q (`dp_lane_unpack_q`) | E (`dp_lane_unpack_e`) |
|---|---|---|---|---|
| **RTL 入口** | [dp_lane_unpack.v](../../../../verilog/unpack/dp_lane_unpack.v) | [dp_lane_unpack.v](../../../../verilog/unpack/dp_lane_unpack.v) (`QE_ONLY=1`) | [dp_lane_unpack_q.v](../../../../verilog/unpack/dp_lane_unpack_q.v) | [dp_lane_unpack_e.v](../../../../verilog/unpack/dp_lane_unpack_e.v) |
| **保留解码原语** | `th_int` + `q_byte` + `e_nibble` | 静态裁剪掉 `th_int`，仅保留 `q_byte` + `e_nibble` | 仅 4×2 个 `q_byte` | 仅 8×2 个 `e_nibble` |
| **尾数寄存器** | 每 Atom 3 段门控（`[7:0]/[10:8]/[15:11]`），共 64 FF | 每 Atom 简化为 2 段（`[7:0]` 公共，`[15:8]` 仅 E 开启），共 64 FF | 4×4b×2 = **32 FF**（1 个共享 DFFE） | 8×4b×2 = **64 FF**（1 个共享 DFFE） |
| **指数寄存器** | 2×10b×2 = 40 FF（含 Atom 0 HiF4 `e2`） | 2×10b×2 = 40 FF（E 模式下几乎全关） | 4×5b×2 = **40 FF**（1 个共享 DFFE） | **0 FF**（HiF4 `e2_a+e2_b` 预计算为 2b `shift_d` 进边带） |
| **边带寄存器** | 15 FF（8b neg + 4b active + 1b all_neg + 2b sp） | 15 FF | **11 FF**（4b neg + 4b active + 2b sp + 1b all_neg） | **10 FF**（8b neg + 2b `out_shift`，无 active/special） |
| **总 S1 载荷 FF** | **119 FF**（多档门控） | **119 FF**（精简门控，零 T/H 组合逻辑） | **83 FF**（3 个 DFFE 桶） | **74 FF**（2 个 DFFE 桶） |

### 各专用版本的裁剪要点
1. **QE (`QE_ONLY=1`)**：通过参数静态删掉全部 `dp_decode_th_int` 和 TF32/FP16/BF16/INT8 选择逻辑，尾数门控从 3 档合为 2 档（低 8b 供 Q/E 共用，高 8b 仅 E 开启）。
2. **Q (`dp_lane_unpack_q`)**：去掉 Atom 分层与所有格式路由 MUX，4 槽直出 `U4` 幅值与 `U5` 指数；仅 3 个同使能 DFFE 桶（总 83 FF），无门控碎片。
3. **E (`dp_lane_unpack_e`)**：彻底删除指数通路、特殊值逻辑与 `active` 掩码；在 S0 直接计算 2-bit `shift_d = is_hif4 ? (e2_a + e2_b) : 2'd2`，S1 仅 2 个 DFFE 桶（总 74 FF）。
