> 功能：定义单一参数化 dp_top 实现任意算力配比（1..16 Group）的拼接机制、编译期静态裁剪、异构动态屏蔽与薄壳 Wrapper 清单；范围：全系列算力配比顶层架构合同；版本：v2.1；修改时间：2026-12-04 13:42:00 +08:00；对应代码：[dp_top.v](../../../verilog/top/dp_top.v)、[files.f](../../../verilog/files.f)、[src/verilog/top/](../../../verilog/top/)。

# 任意算力配比拼接合同（Unified Ratio Composition）

本设计的核心架构目标之一是：**用唯一一份参数化顶层源码 [dp_top.v](../../../verilog/top/dp_top.v)，无损生成从纯低精度小单元（`E64`）到超宽异构扩展单元（`T8H16Q128E256`）的任意算力配比**，同时保持同构配置的零冗余开销与异构配置的低功耗门控。

独立 Q32 的四个 Q 组使 MXFP8 E4M3/E5M2、MXFP6 E3M2/E2M3 的原生 K 都为 32。A/B 各 256 bit，scale 各 32 bit，C/D 使用 FP32。Q32、E64、Q32E64 构成三种纯低精度配比。Q32 复用相同的参数化计算核心，L8、II=1。

---

## 1. 四元组参数化模型与合法性规则

任何配比由四个非负整数唯一定义：
$$\text{Ratio} = (\text{NUM\_BASE\_GROUPS},\ \text{NUM\_QE\_GROUPS},\ \text{NUM\_Q\_GROUPS},\ \text{NUM\_E\_GROUPS})$$

### 1.1 物理槽位排布顺序（Group Index Layout）

在 [dp_top.v](../../../verilog/top/dp_top.v) 中，单一 `generate for (group_index = 0; group_index < TOTAL_GROUPS; ...)` 按固定递增顺序依次实例化四类 Group：

```text
group_index:  [0 .. BASE-1]      [BASE .. Q_LO-1]    [Q_LO .. E_LO-1]    [E_LO .. TOTAL-1]
模块类型:       dp_group           dp_group_qe          dp_group_q           dp_group_e
支持格式:     T / H / Q / E / I       Q / E                 Q                    E
HiF4 槽位:     slot = g             slot = g           无（跳过）         slot = g - NUM_Q
```

### 1.2 配比合法性约束（编译期静态检查）

1. `1 <= TOTAL_GROUPS <= 16`（受 `dp_final_csa_sum` 最大 18 操作数约束：`16 Group + C + cin_sum`）；
2. **任意混搭支持**：`NUM_BASE_GROUPS`、`NUM_QE_GROUPS`、`NUM_Q_GROUPS`、`NUM_E_GROUPS` 四项均独立非负，支持单一、双类、三类乃至全四类 Group 自由拼接；常见标准配比通常按“Base + 单类扩展（E / Q / QE）”或纯低精度（`E64 / Q32E64 / Q32`）组织；
3. **自然算力派生**：
   - `K_TF32 = 2 * NUM_BASE`、`K_FP16/BF16 = 4 * NUM_BASE`、`K_INT8 = 8 * NUM_BASE`（当 `ENABLE_INT8 = 1`）；
   - `K_Q = 8 * (NUM_BASE + NUM_QE + NUM_Q)`；
   - `K_E = 16 * (NUM_BASE + NUM_QE + NUM_E)`。

---

## 2. 三项关键零开销/低功耗拼接机制

### 2.1 编译期静态裁剪（Zero-Overhead Compile-Time Pruning）
[dp_top.v](../../../verilog/top/dp_top.v) 依据配比四元组派生两个关键静态常量，使综合工具自动消除所有无关逻辑：
- **`ALLOW_INT8 = (NUM_BASE_GROUPS > 0) && (ENABLE_INT8 != 0)`**：纯低精度顶层（`E64 / Q32E64 / Q32`）或关闭 INT8 时，静态裁剪全部 S1–S7 `is_int8` 流水触发器、`r5_c_int` 旁路与 S7 `r7_int_result` 寄存器；
- **`HAS_HETERO`**：当且仅当同一实例内存在两种不同能力 Group 时为 `1`。对于所有**同构配置**（`T8H16Q32E64`、`E64`、`Q32E64`、`Q32`），`HAS_HETERO == 0`，静态裁剪 2-bit `{is_q, is_e}` 参与类别流水链（`r1..r6_qe_class`），所有 `s5/s6_source_active` 退化为常量 `1'b1`，**无任何异构控制面积/功耗惩罚**。

### 2.2 异构动态参与门控与屏蔽（Heterogeneous Dynamic Gating & Masking）
当 `HAS_HETERO == 1`（如 `T8H16Q32E256 (4,0,0,12)` 跑 BF16/FP8/INT8，或 `T8H16Q64E64 (4,0,4,0)` 跑 FP4）时，在全流水线形成三道保护：
1. **入口请求拦截**：扩展 Group 的 `in_valid` 仅在所属格式族请求时拉高（`qe_req_valid = req_fire & (in_is_q | in_is_e)`、`q_req_valid = req_fire & in_is_q`、`e_req_valid = req_fire & in_is_e`），空闲时整组 S1–S5 触发器全部保持静默；
2. **S5–S6 参与类别伴随流水**：2-bit `{is_q, is_e}` 随控制链推进至 S5/S6，逐拍产生 `s5_source_active[TOTAL_GROUPS:0]` 与 `s6_source_active[TOTAL_GROUPS:0]`；
3. **S6 门控与读侧零掩码**：`dp_global_align` 使用 `s5_source_active` 屏蔽非参与组的 `E_max`、特殊值、`-0.0` 与 `cin_sum`；S6 叶子寄存器以 `s5_source_active[i]` 做写使能门控，并在 S7 读侧用 `s6_source_active[i]` 清零（即使非参与端口外部灌入 `0xFF` NaN 毒值，输出依然 100% 逐比特精确）。

### 2.3 紧凑 `HIF4_SLOT` 映射
`dp_group_q` 不包含 HiF4 逻辑，因此顶层 `in_hif4_e1/e2` 总线位宽仅按 `HIF4_GROUPS = NUM_BASE + NUM_QE + NUM_E` 计算。E 专用组通过 `HIF4_SLOT = group_index - NUM_Q_GROUPS` 紧密索引，不浪费任何顶层引脚。

---

## 3. 标准配比矩阵与薄壳 Wrapper 清单

所有 14 个命名顶层均位于 `src/verilog/top/`，仅包含参数绑定与端口透传，内部 100% 直接实例化唯一核心 [dp_top.v](../../../verilog/top/dp_top.v)；使用统一清单 [files.f](../../../verilog/files.f)（或各独立 `files_<profile>.f`）即可综合与仿真。

| 配比名 | 四元组 `(B,QE,Q,E)` | 总组数 `G` | `T/H/Q/E/INT8` 容量 | `HAS_HETERO` | 命名 Wrapper 文件 |
|---|---|---:|---|---:|---|
| **`T8H16Q32E64`**（基准） | `(4, 0, 0, 0)` | 4 | `8 / 16 / 32 / 64 / 32` | 0 | [dp_top.v](../../../verilog/top/dp_top.v)（默认） |
| **`E64`** | `(0, 0, 0, 4)` | 4 | `- / - / - / 64 / -` | 0 | [dp_top_e64.v](../../../verilog/top/dp_top_e64.v) / [dp_top_e.v](../../../verilog/top/dp_top_e.v) |
| **`Q32E64`** | `(0, 4, 0, 0)` | 4 | `- / - / 32 / 64 / -` | 0 | [dp_top_q32e64.v](../../../verilog/top/dp_top_q32e64.v) |
| **`Q32`** | `(0, 0, 4, 0)` | 4 | `- / - / 32 / - / -` | 0 | [dp_top_q32.v](../../../verilog/top/dp_top_q32.v) |
| **`T8H16Q32E96`** | `(4, 0, 0, 2)` | 6 | `8 / 16 / 32 / 96 / 32` | 1 | [dp_top_t8h16q32e96.v](../../../verilog/top/dp_top_t8h16q32e96.v) |
| **`T8H16Q32E128`** | `(4, 0, 0, 4)` | 8 | `8 / 16 / 32 / 128 / 32` | 1 | [dp_top_t8h16q32e128.v](../../../verilog/top/dp_top_t8h16q32e128.v) |
| **`T8H16Q32E192`** | `(4, 0, 0, 8)` | 12 | `8 / 16 / 32 / 192 / 32` | 1 | [dp_top_t8h16q32e192.v](../../../verilog/top/dp_top_t8h16q32e192.v) |
| **`T8H16Q32E256`** | `(4, 0, 0, 12)` | 16 | `8 / 16 / 32 / 256 / 32` | 1 | [dp_top_t8h16q32e256.v](../../../verilog/top/dp_top_t8h16q32e256.v) |
| **`T8H16Q64E64`** | `(4, 0, 4, 0)` | 8 | `8 / 16 / 64 / 64 / 32` | 1 | [dp_top_t8h16q64e64.v](../../../verilog/top/dp_top_t8h16q64e64.v) |
| **`T8H16Q96E64`** | `(4, 0, 8, 0)` | 12 | `8 / 16 / 96 / 64 / 32` | 1 | [dp_top_t8h16q96e64.v](../../../verilog/top/dp_top_t8h16q96e64.v) |
| **`T8H16Q128E64`** | `(4, 0, 12, 0)` | 16 | `8 / 16 / 128 / 64 / 32` | 1 | [dp_top_t8h16q128e64.v](../../../verilog/top/dp_top_t8h16q128e64.v) |
| **`T8H16Q64E128`** | `(4, 4, 0, 0)` | 8 | `8 / 16 / 64 / 128 / 32` | 1 | [dp_top_t8h16q64e128.v](../../../verilog/top/dp_top_t8h16q64e128.v) |
| **`T8H16Q96E192`** | `(4, 8, 0, 0)` | 12 | `8 / 16 / 96 / 192 / 32` | 1 | [dp_top_t8h16q96e192.v](../../../verilog/top/dp_top_t8h16q96e192.v) |
| **`T8H16Q128E256`** | `(4, 12, 0, 0)` | 16 | `8 / 16 / 128 / 256 / 32` | 1 | [dp_top_t8h16q128e256.v](../../../verilog/top/dp_top_t8h16q128e256.v) |
