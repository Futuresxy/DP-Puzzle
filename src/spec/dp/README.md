> 功能：汇总单 DP 单元 v2.0 整体微架构、S1–S8 八级流水全景与核心设计亮点；范围：单 DP 完整数据通路与模块化分层；版本：v2.0；修改时间：2026-12-02 10:12:00 +08:00；对应代码：[dp_top.v](../../verilog/top/dp_top.v)、[files.f](../../verilog/files.f)。

# DP 微架构总纲（S1–S8 八级流水与核心优化）

本单元实现支持 11 种精度格式与任意算力配比（`1..16` Group）的标量输出点积器 `D = scaled_dot(A, B) + C`，固定 **8 级流水（L=8）**、**每拍吞吐（II=1）**，默认精度窗口锁定 **`LOCAL_W = 27`、`GLOBAL_W = 37`**。

## 1. S1–S8 八级流水全景

```mermaid
flowchart LR
  S0["输入三源原子握手\nA / B / C / Scale / HiF4"] --> S1["S1: 2层统一解包\nScale解包 + 符号预配对"]
  S1 --> S2["S2: 共享/专用乘法\n2-Lane公共指数MAX\n4x4 Scale系数乘法"]
  S2 --> S3["S3: 局部对齐 / E旁路Pair融合\n反码延迟+1 + 容器Anchor预计算"]
  S3 --> S4["S4: 扁平CSA+唯一CPA\nLane SOP (30b)\n(E专用提前Sum+Abs)"]
  S4 --> S5["S5: Group Sum/Abs\n14x8 Scale乘法 + 无加法器LZD\n统一6端口令牌 + C解包对齐"]
  S5 --> S6["S6: 参与屏蔽全局MAX\n组双向移位 + C单向24b右移\n1级XOR反码 + cin_sum"]
  S6 --> S7["S7: 可扩展CSA(2..18源)\n+ 唯一CPA (40..42b)\nINT32直接输出"]
  S7 --> S8["S8: 单向40b左移规格化\n无比较器26b Subnormal右移\n25b RNE + 特殊值打包"]
```

| 阶段 | 归属层级 | 核心计算 | 关键时序/功耗优化 |
|---|---|---|---|
| **S1** | Lane + Group | 2 层统一解包、Block Scale 无偏解包、符号/特殊值预配对 | 底层 3 个解码原语全仓复用；入口按格式族分组门控 |
| **S2** | Lane + Group | 共享可分裂乘法（Full）或 `4×4` 窄乘法（QE/Q/E）、组内 `MAX`、4×4 Scale 系数乘 | E 模式完全关闭指数 `MAX`；TF32/Q 操作数隔离未用乘法器 |
| **S3** | Lane + Group | 特化位宽局部右移（`THQ/HQ/Q`）、E/INT8 旁路移位器、1 级 XOR 反码、`10b` 容器 `anchor` 预计算 | 消除 S3 28-bit 补码进位链；提前算好 `anchor` 减轻 S5 负担 |
| **S4** | Lane（E 含 Group） | 扁平 `4:2 + 3:2 CSA` + 唯一 30-bit CPA；HiF4 树后 `e2` 拼接 | E 专用在 S3 已完成 Lane 求和，S4 仅寄存 14-bit 组幅值 |
| **S5** | Group + C Path | 组和/取绝对值、共享 `14×8` Scale 乘法、无加法器二分 LZD + `compare_exp`；同拍 `dp_c_unpack` 解包 `C` | **四类 Group 统一 6-端口出口**；无 `out_z`；3 段精度门控输出 |
| **S6** | DP-Top | 参与掩码 `in_source_active` 屏蔽、全局 `E_max`、Group 双向移位、**C 单向 24-bit 右移**、1 级 XOR 反码 + `cin_sum` | 清除 `in_z`；37-bit 进位链移出 S6；非参与扩展组叶子寄存器时钟门控 |
| **S7** | DP-Top | 参数化 `dp_final_csa_sum`（`2..18` 操作数）+ 唯一 CPA；INT32 直接截断锁存 | 对称 10-XOR 压缩树覆盖 1..16 组扩展；INT32 `C` 直通吸收 |
| **S8** | DP-Top | 单 40~42b 左移规格化、无比较器 26b 5 级 sticky subnormal 右移、统一 25b RNE 进位与特殊值打包 | 消除冗余比较器，单路进位同时处理 RNE、subnormal 进位与 `Inf` 溢出 |

## 2. 六大核心微架构亮点

1. **三层解耦与统一 S5 契约**：所有 4 类 Group（Full / QE / Q / E）对外暴露完全相同的 6-端口 S5 接口与时序，实现任意 `1..16` Group 算力配比的**单一顶层即插即用拼接**（[ratio-composition.md](dptop/ratio-composition.md)）。
2. **专用单元极致裁剪**：`dp_group_e` 消除指数 `MAX` / 桶形移位器并压缩至 22 FF；`dp_group_q` 彻底省去 `14×8` Scale 乘法器与 HiF4 端口；`dp_group_qe` 用 8×`4×4` 替代 `11×11` 宽阵列（[lane/](lane/README.md)、[group/](group/README.md)）。
3. **两级延迟反码（Delayed Ones'-Complement）**：S3 与 S6 均以 1 级 XOR 反码替代宽补码加法器，将 `+1` 进位聚合成窄 `cin_sum` 交给 S4 / S7 CSA 树顺带吸收。
4. **S5 LZD 仅计数 + S6 单次双向移位 + C 单向右移**：砍掉 S5 宽规格化移位器，消除 S6 冗余 `in_z` 减法器；利用 C 天然 MSB 对齐特性，将 C 的 S6 移位器缩减为单向 24-bit 右移。
5. **编译期静态裁剪 + 异构动态参与门控**：同构配置零 INT8 / 零参与类别 FF 开销；异构配置下 `in_source_active` 全面隔离非参与扩展组的 `E_max`、特殊值、`-0.0` 与时钟翻转。
6. **位宽精准定标（`LOCAL_W=27, GLOBAL_W=37`）**：在 308,500 笔全格式数据集上对标 NVIDIA B200 精准收敛窗口，较旧版 `(28, 40)` 进一步缩减移位器、叶子寄存与 CSA 面积功耗。

## 3. 导航索引

- **跨层公共合同**：[数值与特殊值](common/numerics-and-formats.md) · [逐级定点位宽](common/stage-bitwidths.md) · [顶层接口与布局](common/interface-and-layout.md)
- **三层微架构规格**：[Lane 层](lane/README.md) · [Group 层](group/README.md) · [DP-Top 层](dptop/README.md)
- **验证与 PPA 闭环**：[验证框架与 DC/GLS 功耗合同](verification-and-ppa.md)
