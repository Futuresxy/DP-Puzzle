> 功能：定义统一参数化 dp_top 的顶层端口、三源原子握手、输入总线与 Scale/HiF4 布局及合法性控制；范围：DP-Top 外部接口合同；版本：v2.0；修改时间：2026-12-02 10:05:00 +08:00；对应代码：[dp_top.v](../../../verilog/top/dp_top.v)、[dp_defs.vh](../../../verilog/parameter/dp_defs.vh)、[dp_functions.vh](../../../verilog/parameter/dp_functions.vh)。

# 顶层接口、输入布局与逐请求控制（Interface & Data Layout）

## 1. 顶层参数与派生总线位宽

统一顶层 [dp_top.v](../../../verilog/top/dp_top.v) 由四个组数参数决定全部物理端口宽度，记 `G = TOTAL_GROUPS = NUM_BASE_GROUPS + NUM_QE_GROUPS + NUM_Q_GROUPS + NUM_E_GROUPS`（`1..16`），`H = HIF4_GROUPS = NUM_BASE_GROUPS + NUM_QE_GROUPS + NUM_E_GROUPS`（`0..16`）：

| 端口组 | 端口名 | 方向 | 位宽 | 说明 |
|---|---|---|---|---|
| **时钟/复位** | `clock` / `rst_n` | IN | `1` / `1` | 单时钟，同步低有效复位 |
| **三源握手** | `in_{a,b,c}_valid` / `out_{a,b,c}_ready` | IN / OUT | `1` | 三源原子握手（Atomic Handshake） |
| **操作数 A/B** | `in_a` / `in_b` | IN | `64 * G` | 每 Group 64-bit（2 Lane × 32-bit），小端紧密打包 |
| **累加源 C** | `in_c` | IN | `32` | FP32 或 INT32 |
| **格式控制** | `in_{a,b}_datatype` / `in_c_datatype` | IN | `4` / `1` | 逐请求切换（Per-Request），无会话锁存 |
| **Block Scale** | `in_scale_{a,b}` / `in_scale_{a,b}_datatype` | IN | `8 * G` / `2` | 每 Group 独立 1 字节 Scale 槽位 |
| **HiF4 元数据** | `in_hif4_e1_{a,b}` / `in_hif4_e2_{a,b}` | IN | `max(1, 4*H)` / `max(1, 2*H)` | **紧凑槽位（Compact HIF4_SLOT）**，跳过纯 Q 组 |
| **事务边界** | `in_last` | IN | `1` | 随流水线逐拍传递 8 拍至 `out_last` |
| **结果输出** | `out_valid` / `out_d` / `out_d_datatype` / `out_last` | OUT | `1 / 32 / 1 / 1` | 无背压（No Backpressure），固定延迟 `L = 8` |

## 2. 原子握手与静态合法性检查（Tuple Legality）

在 [dp_top.v](../../../verilog/top/dp_top.v) 入口组合计算 `req_fire`：

1. **编译期能力使能**：根据配比参数自动生成常量 `ALLOW_TH`、`ALLOW_INT8`、`ALLOW_Q`、`ALLOW_E`；请求格式必须落入当前配比启用的格式族内（`datatype_supported == 1`）。
2. **输入元组一致性（`tuple_legal`）**：
   - `in_a_datatype == in_b_datatype`；
   - `in_c_datatype == (ALLOW_INT8 && in_is_int8)`（浮点配 `FP32`，INT8 配 `INT32`）；
   - `in_scale_a_datatype == in_scale_b_datatype == scale_type(in_a_datatype)`。
3. **原子接收（Atomic Handshake）**：
   $$\text{req\_fire} = \text{rst\_n} \land \text{in\_a\_valid} \land \text{in\_b\_valid} \land \text{in\_c\_valid} \land \text{tuple\_legal}$$
   三个源共用同一就绪信号 `out_a_ready = out_b_ready = out_c_ready = req_fire`。任意一源无效或格式元组非法时整笔请求被拒绝（不入水、输出气泡）。

## 3. 操作数、Scale 与 HiF4 总线打包布局

### 3.1 每 Group 64-bit 操作数切片

Group `g`（`0 <= g < G`）固定取 `in_a[g*64 +: 64]` 与 `in_b[g*64 +: 64]`，低索引元素在低位（Little-Endian）：

| 格式族 | 每 Group 元素布局（64-bit 内） | 有效位约束 |
|---|---|---|
| **TF32** | 2 × 32-bit（Lane 0 取 `[31:0]`，Lane 1 取 `[63:32]`） | 低 13 位须清零（`[12:0] = 0`） |
| **FP16 / BF16** | 4 × 16-bit（每 Lane 2 元素） | 全 16-bit 有效 |
| **MXFP8 / INT8** | 8 × 8-bit（每 Lane 4 元素） | 全 8-bit 有效 |
| **MXFP6** | 8 × 8-bit 槽位（每 Lane 4 元素） | 6-bit 元素置于高 6 位 `[7:2]`，低 2 位 `[1:0] = 0` |
| **MXFP4 / NVFP4 / HiF4** | 16 × 4-bit Nibble（每 Lane 8 元素，偶数低 4b、奇数高 4b） | 全 4-bit 有效 |

### 3.2 每 Group Scale 广播映射

硬件接口为每个 Group 提供独立 8-bit Scale 槽位 `in_scale_{a,b}[g*8 +: 8]`；上层（或测试驱动）按共享块粒度广播：

- **NVFP4（块大小 16 = 1 Group）**：块 `g` 直连 Group `g`；
- **MXFP4（块大小 32 = 2 Group）**：块 `g/2` 广播至 Group `2k, 2k+1`；
- **MXFP8 / MXFP6（块大小 32 = 4 Group）**：块 `g/4` 广播至连续 4 个 Group；
- **HiF4（块大小 64 = 4 Group）**：块 `g/4` 广播至连续 4 个 Group（`K=96` 尾块 2 个 Group 共享第 2 块 Scale）。

### 3.3 紧凑 HiF4 元数据槽位（Compact `HIF4_SLOT`）

当配比中存在纯 Q 扩展组（`NUM_Q_GROUPS > 0`）时，纯 Q 组不处理 FP4，因此 `in_hif4_e1/e2` 总线仅按具备 E 能力的 Group 总数 `H = NUM_BASE + NUM_QE + NUM_E` 分配：
- Base 组与 QE 组占用槽位 `slot = group_index`；
- E 专用组跳过中间的纯 Q 组，占用 `slot = group_index - NUM_Q_GROUPS`；
- 每个槽位分配 **4-bit `e1`**（2 Lane × 2 个 4-elem 子块）与 **2-bit `e2`**（2 Lane × 1 个 8-elem 子块）。

## 4. 复位与气泡行为（Reset & Bubble Policy）

- **同步低有效复位 `rst_n`**：仅清零所有各级 `valid` 触发器（`dp_lib_DFFRU`）；数据路径触发器（`dp_lib_DFFE`）不带复位端，降低复位树扇出与面积。
- **气泡推进与数据保持**：空拍时 `valid = 0` 逐拍前推，各级数据寄存器使能关闭并保持上一有效值（Clock-Gating Friendly），降低无效切换功耗。
