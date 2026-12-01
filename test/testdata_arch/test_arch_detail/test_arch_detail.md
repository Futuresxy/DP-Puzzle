# 多精度张量点积单元数值验证与精度评估框架设计

## 1. 引言与总体测试架构

随着大语言模型（LLM）及多模态模型向低比特与微缩放块浮点（Microscaling, MX）方向演进，现代张量计算单元需要同时兼容传统高精度浮点（TF32、FP16、BF16）、微缩放块浮点（MXFP8、MXFP6、MXFP4、NVFP4）、分级块浮点（HiF4）以及定点整数（INT8、UINT8）等多种数值格式。在硬件微架构设计中，点积单元（Dot-Product Unit, DP）内部累加器的对齐窗口位宽、保护位（Guard/Round/Sticky Bits）配置以及舍入截断策略，直接决定了芯片的面积、功耗、关键路径延迟（PPA）与最终数值精度之间的折中边界。

在验证此类多精度点积单元时，传统验证手段面临三方面局限：
1. **单点随机采样盲区**：单纯依赖常规正态或均匀分布随机数进行测试，正负舍入误差在统计上易发生相互抵消，难以暴露内部累加器位宽不足所引发的“大数吃小数（Swamping）”与跨块对齐精度退化问题；
2. **单一基准缺失**：若仅对比绝对精确的数学模型，难以判断有限位宽硬件设计在工业界是否可接受；若仅逐比特对齐特定商用芯片（如 NVIDIA GPU），则会不必要地约束自研微架构的硬件实现自由度；
3. **测试激励与评价耦合**：不同数值场景（如 `NaN/Inf` 特殊值、极端正负相消与真实大模型激活分布）对误差度量的数学敏感度截然不同，缺乏统一的分层存储与解耦评估机制将严重制约后续多位宽参数扫描（Design Space Exploration, DSE）的效率。

针对上述问题，本文构建了一套**“统一激励生成—三路同源执行—解耦分桶评估”**的多精度点积单元端到端数值验证与精度评估框架，其总体架构如图 1 所示。

![多精度点积单元验证与精度评估总体框架](./dp_test_framework.png)

```mermaid
flowchart LR
    subgraph S1["阶段一：统一测试激励生成"]
        SYN["合成特征激励生成器<br/>(Vortex 6 类边界 + 3 类硬件压力)"]
        LLM["真实大模型负载提取器<br/>(Qwen3-8B BF16 Prefill 5 类大 GEMM)"]
        BIN["统一二进制数据集 dataset_v1<br/>(12 种格式 / 331,000 组点积 / 23 MB)<br/>a/b_data, c_init, scale, hif4 meta, category_id"]
        SYN --> BIN
        LLM --> BIN
    end

    subgraph S2["阶段二：三路同源计算执行"]
        G["路径 A：高精度数学基准<br/>GNU MPFR 256-bit 精确乘加<br/>输出 golden_fp64 / golden_rne_fp32 / abs_sum"]
        NV["路径 B：NVIDIA B200 工业基准<br/>纯单指令 tcgen05.mma (enable_input_d=1)<br/>TMEM 预加载 C / 零 Epilogue / SASS 验证"]
        DUT["路径 C：自研 DP 单元 (CModel / RTL)<br/>扫内部累加器位宽 W_acc 与舍入策略<br/>覆盖全部 12 种格式 (含 HiF4)"]
    end

    subgraph S3["阶段三：解耦分桶精度评估"]
        EVAL["四级分桶评价引擎 (eval_accuracy.py)<br/>特殊值规则 / 定点零误差 / 常规四联指标 / 压力桶 η 与有效位宽"]
        VER["同精度层级判定与位宽探索报告<br/>以 B200 实测误差包络为参照定位 PPA 最优位宽"]
        EVAL --> VER
    end

    BIN --> G
    BIN --> NV
    BIN --> DUT
    G --> EVAL
    NV --> EVAL
    DUT --> EVAL
```

整个验证框架由三个相互解耦的阶段组成：
* **阶段一（统一测试激励生成）**：融合数值边界合成激励与真实大语言模型（Qwen3-8B）推理负载，按各数据格式在硬件中的单拍原生点积长度 $K$ 生成包含初始累加值 $C$ 的完整点积测试集，并固化为平台无关的扁平二进制格式；
* **阶段二（三路同源执行）**：将同一份二进制激励同时输入 **256-bit GNU MPFR 数学高精度模型**、**NVIDIA Blackwell B200 原生 `tcgen05` 单指令测试内核**（覆盖 11 种 NV 支持格式）以及**自研多精度点积单元（CModel 与 Verilog RTL，覆盖含 HiF4 在内的全部 12 种格式）**；
* **阶段三（解耦分桶精度评估）**：独立于计算后端，依据每条激励携带的类别标签（`category_id`），分别计算自研设计与 B200 相对 MPFR 数学真值的多维度误差，以“与工业界旗舰 B200 处于同一精度层级”作为约束条件，定量指导点积单元内部累加位宽的选型与验证。

---

## 2. 多精度测试激励数据集构建方案

### 2.1 数据格式覆盖与原生并行度定义

参考开源 GPU 张量核心单元测试（Vortex `tcu_fedp`）的单元级验证范式，点积单元的数值误差本质上产生于单次硬件点积内部的乘积对齐、树形累加位宽截断以及与初始累加值 $C$ 合并的阶段。因此，本框架针对单个点积单元进行激励构造，每条测试用例表示一次完整的带初值缩放点积运算 $D = \sum_{k=0}^{K-1} \tilde{a}_k \tilde{b}_k + C$，其向量长度 $K$ 严格对应 Blackwell `tcgen05` 单条指令及自研 DP 单元的原生单拍并行度，而多拍长累加过程中的大数吃小数现象则通过注入具有不同指数跨度的非零 FP32 初值 $C$ 来等效覆盖。

本测试集共覆盖 **12 种具体数值格式**，各格式的位宽、原生长度 $K$、块缩放因子（Scale Factor）规范及存储布局如表 1 所示。

| 格式族 | 格式标识 | 原生 $K$ | 元素编码与位宽 | 块大小 | Scale / Metadata 编码规范 | 磁盘存储格式 | 参与对比路径 |
| :--- | :--- | ---: | :--- | ---: | :--- | :--- | :--- |
| **T** | `tf32` | 8 | 1s+8e+10m（19b） | - | 无 | `uint32[N, 8]`（FP32 低 13b 为 0） | Golden / B200 / DUT |
| **H** | `fp16` | 16 | 1s+5e+10m（16b） | - | 无 | `uint16[N, 16]` | Golden / B200 / DUT |
| **H** | `bf16` | 16 | 1s+8e+7m（16b） | - | 无 | `uint16[N, 16]` | Golden / B200 / DUT |
| **Q** | `mxfp8_e4m3` | 32 | 1s+4e+3m（8b，无 Inf） | 32 | UE8M0（bias=127, `0xFF`=NaN） | `uint8[N, 32]` | Golden / B200 / DUT |
| **Q** | `mxfp8_e5m2` | 32 | 1s+5e+2m（8b） | 32 | UE8M0（bias=127, `0xFF`=NaN） | `uint8[N, 32]` | Golden / B200 / DUT |
| **Q** | `mxfp6_e3m2` | 32 | 1s+3e+2m（6b，无 Inf/NaN） | 32 | UE8M0（bias=127, `0xFF`=NaN） | `uint8[N, 32]`（左对齐，高 6b 有效 `[7:2]`，低 2b 补 0） | Golden / B200 / DUT |
| **Q** | `mxfp6_e2m3` | 32 | 1s+2e+3m（6b，无 Inf/NaN） | 32 | UE8M0（bias=127, `0xFF`=NaN） | `uint8[N, 32]`（左对齐，高 6b 有效 `[7:2]`，低 2b 补 0） | Golden / B200 / DUT |
| **E** | `mxfp4_e2m1` | 64 | 1s+2e+1m（4b，无 Inf/NaN） | 32 | UE8M0（2 块/向量） | `uint8[N, 32]`（`u4x2`：偶低 4b，奇高 4b） | Golden / B200 / DUT |
| **E** | `nvfp4_e2m1` | 64 | 1s+2e+1m（4b，无 Inf/NaN） | 16 | 非负 FP8 E4M3（4 块/向量，`0x7F`=NaN，**不含张量级 FP32 Scale**） | `uint8[N, 32]`（`u4x2`） | Golden / B200 / DUT |
| **E** | `hif4` | 64 | S1P2 符号幅值（4b） | 64 | 组级无符号 E6M2（bias=48, `0xFF`=NaN）+ 8×1b `e2` + 16×1b `e1` | `uint8[N, 32]`（`u4x2`）+ 独立 `e1/e2` 文件 | **Golden / DUT**（NV 不支持） |
| **I** | `int8` | 32 | 有符号 8b 整数 `[-128, 127]` | - | 无（INT32 累加） | `int8[N, 32]` | Golden / B200 / DUT |
| **I** | `uint8` | 32 | 无符号 8b 整数 `[0, 255]` | - | 无（INT32 累加） | `uint8[N, 32]` | Golden / B200 / DUT |

说明两点硬件边界约定：
1. **NVFP4 缩放边界**：在真实 GPU 部署中，NVFP4 的张量级全局 FP32 缩放因子通常在 Tensor Core 外部由 CUDA Core 标量后处理完成，不进入点积硬件通路，因此本测试集仅保留 Tensor Core 内部直接参与计算的块级非负 E4M3 缩放因子（Block Size = 16）。
2. **HiF4 分级数值映射**：严格遵循 HiFloat4 三级缩放规范（存储开销 4.5 bits/element），每 64 个元素共享 1 个无符号 E6M2 组级缩放因子（无次规格化数，`0x00` 表示 $2^{-48}\times 1.00$，`0xFE` 表示 $2^{15}\times 1.50$，`0xFF` 为 NaN），每 8 个元素共享 1-bit 二级指数 $e_2$，每 4 个元素共享 1-bit 一级指数 $e_1$，单元素采用 S1P2 符号幅值编码（幅值 $m_i \in \{0,\dots,7\}$），第 $i$ 个元素的精确数学值为：
   $$v_i = (-1)^{s_i} \cdot \left(m_i \cdot 2^{-2}\right) \cdot 2^{e_1[\lfloor i/4 \rfloor]} \cdot 2^{e_2[\lfloor i/8 \rfloor]} \cdot \text{E6M2}(\text{scale}_{\text{group}})$$

### 2.2 分层分桶激励构造策略

在保留 Vortex `tcu_fedp` 全部 6 类浮点边界特征的基础上，本框架进一步引入了针对硬件累加位宽的“大数吃小数（`swamping`）”、针对微缩放格式跨组对齐的“大跨度块缩放（`wide_scale`）”以及源自真实大语言模型的“真实工作负载（`real_qwen3_8b`）”，共构建 **9 个独立测试分桶**（通过 `category_id.bin` 逐条标记），各分桶的样本规模与构造原理如表 2 所示。

| 分桶 ID | 分桶名称 | 单格式条数 | 构造机制与硬件验证目标 |
| :---: | :--- | ---: | :--- |
| `0` | `zeros` | 500 | 全零向量、正负零（`±0.0`）混合及随机稀疏零注入，验证零值乘法与符号位逻辑 |
| `1` | `infinities` | 500 | 注入 `±Inf`、`0 × Inf` 及 `Inf + (-Inf)` 组合；对无 Inf 格式（E4M3/MXFP6/FP4/HiF4）注入最大有限值与极大 Scale 组合，测试 FP32 输出溢出边界 |
| `2` | `nans` | 500 | 注入静默/信令 NaN（qNaN/sNaN）载荷，并在 MX（`UE8M0=0xFF`）、NVFP4（`UE4M3=0x7F`）及 HiF4（`E6M2=0xFF`）中注入 Scale NaN，验证异常传播 |
| `3` | `normals` | 6,000 | 40% 继承 Vortex 边界码点（最小规格化数、最大有限数、近 1 数及全指数随机）、35% 标准正态分布 $\mathcal{N}(0,1)$、25% 全正均匀分布 $\mathcal{U}(0,1)$，覆盖日常平均精度 |
| `4` | `subnormals` | 3,000 | 最小/最大/随机次规格化输入及次规格化×规格化组合（HiF4 取最小幅值与最小 E6M2 缩放），检验渐进下溢与齐零刷新（FTZ）行为 |
| `5` | `real_qwen3_8b` | 10,000 | 从 **Qwen3-8B（BF16）** 真实 Prefill 前向推理中提取 5 个典型大 GEMM 层的输入矩阵，沿 $K$ 维切片并保留真实前缀部分和 $C_{\text{fp32}}$，经确定性量化器生成各精度输入 |
| `6` | `cancel` | 3,000 | 构造对称正负相消项 $(a_j, -a_j)$ 并叠加极小残余项或极小初值 $C$，专考内部保护位（Guard/Sticky）与抵消后的有效尾数保留能力 |
| `7` | `swamping` | 3,000 | 50% 为向量内注入指数差 8~22 的大数吃小数场景；50% 为正常点积叠加指数高出 10~24 位的大累加初值 $C$，直接暴露内部对齐移位位宽瓶颈 |
| `8` | `wide_scale` | 3,000 | 仅面向块缩放格式：在多块格式（MXFP4/NVFP4）相邻块间注入大指数差 Scale，在单块格式中拉大乘积 Scale 与初值 $C$ 的指数跨度，专考跨组对齐位宽 |

> **真实大语言模型负载提取细节**：利用本地部署的 **Qwen3-8B**（BF16 权重，隐藏层维度 4096，中间层维度 12288）运行长度为 128 Token 的真实 Prefill 前向推理（前 6 个 Transformer 层，覆盖从浅层平滑分布到深层极端激活离群值 `absmax=92.0` 的完整演化），截取 `L1_down_proj`（典型大离群值层）、`L1_gate_proj`、`L5_q_proj`、`L5_o_proj` 和 `L5_down_proj` 共 5 个代表性大 GEMM 的输入激活矩阵 $X$ 与权重矩阵 $W$。从每个 GEMM 中随机采样 2,000 组长度为 64 的向量切片（共计 10,000 组），并对其中一半样本精确计算其在原 GEMM 中前序维度 $[0, k_0)$ 的真实部分和作为初始累加值 $C_{\text{fp32}}$。随后，针对每种目标格式截取前 $K$ 维并采用确定性 RNE 块量化算法映射至对应编码格式。

全数据集共包含 **331,000 组**点积用例，总磁盘体积仅 **23 MB**。所有数据均以小端序（Little-Endian）扁平二进制文件（`a_data.bin`、`b_data.bin`、`c_init.bin`、`a_scale.bin`、`b_scale.bin`、`a_e1.bin`、`a_e2.bin`、`category_id.bin`）配合全局元数据 `manifest.json` 固化存储，确保 C++、CUDA、Python 与 Verilog Testbench 均可零解析歧义地直接读取。

---

## 3. 高精度数学基准模型（MPFR Golden）设计

为消除普通浮点仿真中因累加顺序不同、中间位宽截断以及中间上/下溢所引入的系统性误差，本框架基于 C++20 与 **GNU MPFR（Multiple Precision Floating-Point Reliable Library）** 构建了 256-bit 尾数精度的数学真值计算模型（`golden_mpfr.cpp`）。

### 3.1 256-bit 尾数无损性位宽分析

任意二进制有限浮点数均可唯一表示为整数尾数与 2 的整数次幂之积。以 **NVFP4**（$K=64$，`E2M1` 元素与 `UE4M3` 块级缩放因子）为例进行精确位宽分析：
* 单元素 `E2M1` 的幅值范围为 $[2^{-1}, 6]$，块缩放 `UE4M3` 的正有限值范围为 $[2^{-9}, 448]$，故缩放后单元素的最小非零步长为 $2^{-10}$，最大幅值为 $2688 < 2^{12}$；
* 单项乘积 $a_k b_k$ 的最小非零步长为 $2^{-20}$，最大幅值为 $2688^2 < 2^{23}$，其最高有效位至最低有效位的完整定点跨度仅需 $22 - (-20) + 1 = 43\text{ bit}$；
* 64 项点积累加最多带来 $\log_2(64) = 6\text{ bit}$ 的幅值增长，因此整个 64 项 NVFP4 点积的绝对精确数学和从最高位到最低位仅占 **$49\text{ bit}$（含符号 50 bit）**，远小于 MPFR 的 256-bit 尾数窗口。

同理，对于 **TF32**（$K=8$，11-bit 有效尾数），单项乘积尾数为 22 bit，8 项求和增长 3 bit，在常规、真实模型及 `swamping`（指数跨度 $\le 24$）测试中总跨度远低于 256 bit；同时 MPFR 内部采用 64-bit 有符号指数域（范围达 $\pm 2^{62}$），可完全避免硬件或 FP32 仿真中因大数相乘导致的中间上溢或小数相乘导致的中间下溢，等效于数值计算理论中的 **Kulisch 超级累加器**。

### 3.2 三阶段精确计算与 RNE 舍入流程

MPFR Golden 模型的计算严格分为三个阶段：
1. **比特级无损解码**：直接读取二进制原始码点，按 IEEE-754、OCP MX v1.0 及 HiF4 规范解析出符号、无偏指数与整数尾数，调用 `mpfr_set_ui_2exp` 无损写入 256-bit MPFR 变量，全程不经过宿主机 `float` 中转，解码误差严格为 0；
2. **256-bit 宽窗口精确乘加**：在 256-bit 精度下依次执行 `mpfr_mul` 与 `mpfr_add` 完成 $\sum_{k=0}^{K-1} a_k b_k + C$，同时同步累计绝对值之和 $\sum_{k=0}^{K-1} |a_k b_k| + |C|$（输出为 `golden_abs_sum_fp64.bin`，用于后续条件数归一化后向误差计算）；
3. **规格化与精确 L/G/S 单次舍入**：MPFR 在每次乘加后均维持已规格化不变量（利用前导 0 检测将最高有效位固定对齐至第 255 位）。最终调用 `mpfr_get_flt(acc, MPFR_RNDN)` 量化至 FP32 时，依次执行指数范围判定（上溢输出 `±Inf`、次规格化区执行渐进下溢右移、彻底下溢输出带符号 `±0.0`），并切分出保留区最低位 `L`（第 24 位）、保护位 `G`（第 25 位）以及将**剩余全部 231 位做按位或运算得到的精确粘滞位 `S`（Sticky Bit）**，依据 IEEE-754 最近偶数舍入规则 $\text{round\_up} = G \land (L \lor S)$ 执行单次舍入与后规格化，生成理论最优的 `0 ULP` 参考真值 `golden_rne_fp32.bin` 及高精度残差参考 `golden_fp64.bin`（对 `INT8/UINT8` 则在 `int64` 中精确累加后输出 `golden_int32.bin`）。

---

## 4. NVIDIA Blackwell B200 原生 `tcgen05` 工业基准采集方案

### 4.1 规避通用 GEMM Epilogue 失真的必要性

在 NVIDIA Blackwell 架构（B200，`sm_100a`）上，第五代张量核心引入了基于张量内存（Tensor Memory, TMEM）的 `tcgen05.mma` 异步矩阵乘加指令。若直接调用标准 CUTLASS `GemmUniversal` 通用矩阵乘模板执行 $D = \alpha AB + \beta C$，其默认调度存在两处与单点积单元硬件评测目标不符的机制：
1. 首拍 `tcgen05.mma` 指令默认将 `enable_input_d` 谓词置 0（从零开始累加 $AB$），而将非零初值 $+C$ 推迟至末尾 Epilogue 阶段由 **CUDA Core 的 `FFMA` 指令**按完整 IEEE FP32 RNE 精度完成；
2. 当硬件 $K$ 长度小于模板固定 Tile 维度（如 $K=32$ 补零至 128）时，额外的补零块可能导致特殊值测试中出现伪溢出差异。

上述机制会掩盖 Blackwell `tcgen05` 内部累加器与 TMEM 中非零部分和 $C$ 直接对齐合并时的真实硬件位宽截断特性。为此，本文放弃通用 GEMM Epilogue 路径，基于 CuTe SM100 底层原语直接构建了**纯单条 `tcgen05` 指令（`enable_input_d = 1`、零 Epilogue、零 $K$ 维补零）**的工业基准采集内核（`b200_tcgen05_all.cu`），通过 Modal 云端 GPU 平台在单卡 NVIDIA B200 上完成了全部 11 种 NV 支持格式的实测采集。

### 4.2 纯单指令 `tcgen05`（`enable_input_d = 1`）内核架构

由于 `tcgen05.mma.cta_group::1` 指令的最小硬件 Tile 形状为 $128 \times 64 \times K_{\text{native}}$，本内核采用**对角线隔离封装机制**，在一个线程块（CTA，128 线程）内单次发射即可独立完成 64 组点积用例的精确隔离计算，执行流水线如图 2 所示。

```mermaid
flowchart TD
    A["Host 端按 64 用例/Batch 封装<br/>行 r 存 A[idx, 0:K] | 列 r 存 B[idx, 0:K] | 对角线 (r,r) 存 C[idx]<br/>(MXFP6 按 B6x16_P32 打包; Scale 按 SfKMajorAtom 打包)"]
    B["Step 1: TMEM 分配与初值 C 预加载<br/>TMEM::Allocator1Sm 分配 128 列<br/>tcgen05.st (SM100_TMEM_STORE_32dp32b1x) 将 C 直接写入 TMEM[0..63]"]
    C["Step 2: 块缩放因子与 SMEM 操作数就绪<br/>tcgen05.st (SM100_TMEM_STORE_32dp32b4x) 将 SFA/SFB 写入 TMEM[64..71]<br/>A/B 载入 SMEM (Layout_K_INTER_Atom) + fence.proxy.async"]
    D["Step 3: 发射唯一一条原生 tcgen05.mma 指令<br/>强制 UMMA::ScaleOut::One (enable_input_d = 1, SASS 谓词 UPT)<br/>在 Tensor Core 内部直接完成 D = A*B + C (原生 K=8/16/32/64)"]
    E["Step 4: TMEM 直读回写 (零 Epilogue)<br/>wait_barrier -> tcgen05.ld (SM100_TMEM_LOAD_32dp32b1x)<br/>提取对角线 D[r, r] 保存为 b200_out.bin (全程 FADD/FFMA = 0)"]
    A --> B --> C --> D --> E
```

关键硬件实现细节如下：
1. **对角线用例隔离**：在 $128 \times 64$ 输出矩阵中，第 $r$ 组用例（$r \in [0, 63]$）的输入向量 $A$ 置于矩阵第 $r$ 行、输入向量 $B$ 置于第 $r$ 列、初始累加值 $C$ 置于对角线位置 $(r, r)$（非对角线 $C$ 置 0）。由于对角线元素 $D_{r,r}$ 仅依赖第 $r$ 行与第 $r$ 列，即使某一用例包含 `NaN` 或 `Inf`，也绝不会污染同一 Batch 内其他 63 组用例的对角线输出；
2. **TMEM 预加载与 `UPT` 强制使能**：通过 `SM100_TMEM_STORE_32dp32b1x`（`tcgen05.st`）将 `c_init` 预先写入 TMEM 累加器列 `[0..63]`，并在发射唯一一条 `tcgen05.mma` 时将 `scaleC` 硬编码为 `1`（`UMMA::ScaleOut::One`），确保底层机器码谓词恒为 `UPT`（`enable_input_d = 1`），由张量核心内部一步完成 $A \cdot B + C$；
3. **块缩放因子 TMEM 布局与 MXFP6 `B6x16_P32` 打包**：针对 6 种微缩放格式，严格遵循 Blackwell `SfKMajorAtom` 硬件交错规范，通过 `SM100_TMEM_STORE_32dp32b4x` 将 `SFA/SFB` 直接写入 TMEM 列 `[64..71]`；针对 `MXFP6 (E3M2/E2M3)`，在共享内存中严格按照 Blackwell `tcgen05.mma.kind::mxf8f6f4` 的 `B6x16_P32` 硬件格式将每 16 个 6-bit 元素紧密位打包至每 16 字节块的前 12 字节（96 bit）并在末尾补 4 字节零；
4. **SASS 静态反汇编指令验证**：编译目标固定为 `sm_100a`，运行前通过 `cuobjdump --dump-sass` 对最终二进制进行指令级核验，确认全部 11 个计算核均精准命中且仅发射 1 条带 `UPT` 谓词的 Blackwell 第五代张量指令（`UTCHMMA` 覆盖 TF32/FP16/BF16、`UTCIMMA` 覆盖 INT8/UINT8、`UTCQMMA` 覆盖 MXFP8/MXFP6、`UTCOMMA` 覆盖 MXFP4、`UTCOMMA.4X` 覆盖 NVFP4），且整个可执行文件中 CUDA Core 浮点加/乘加指令（`FADD` / `FFMA`）计数严格为 **0**。

---

## 5. 解耦式精度评估体系与 B200 实测基准画像

### 5.1 四级分桶精度评价标准

由于不同激励分桶的数值性质存在本质差异（例如特殊值无法做减法，极端正负相消时真值趋近于 0 导致传统单点相对误差发散），本框架在独立评测模块（`eval_accuracy.py`）中构建了与工业界（PyTorch `assert_close`、CUTLASS）及学术界（Higham 浮点误差理论）接轨的**四级分桶评价体系**：

1. **特殊值逻辑桶（`zeros` / `infinities` / `nans`）**：采用规则一致率检验 `NaN` 位置、`Inf` 及其符号、`±0` 行为是否与 MPFR 真值一致，要求 **100% 通过**；
2. **定点整数格式（`int8` / `uint8`）**：整数累加不存在舍入误差，要求最大绝对误差 $\text{MaxAE} = 0$（**100% 逐比特精确一致**）；
3. **常规与真实模型桶（`normals` / `subnormals` / `real_qwen3_8b`）**：采用四联指标综合评估：
   * **全局相对 $L_2$ 误差与信噪比（SQNR）**：
     $$\text{Rel-}L_2(Y) = \frac{\|Y - R_{\text{fp64}}\|_2}{\|R_{\text{fp64}}\|_2}, \qquad \text{SQNR}(Y) = -20\log_{10}\big(\text{Rel-}L_2(Y)\big) \text{ (dB)}$$
   * **余弦相似度（Cosine Similarity）**：$\text{CosSim}(Y, R) = \frac{Y \cdot R}{\|Y\|_2 \|R\|_2}$；
   * **双容差通过率（AllClose Rate）**：统计满足 $|y_i - r_i| \le 10^{-6} + 10^{-5}|r_i|$ 的样本比例；
   * **ULP 刻度误差**：统计相对理想单次舍入真值 `golden_rne_fp32` 的 `Mean ULP` 与 `P99.9 ULP`；
4. **硬件压力桶（`cancel` / `swamping` / `wide_scale`）**：在真值可能抵消为 0 的病态点积中，引入**条件数归一化后向误差（Normalized Backward Error）$\eta$** 及其对应的**有效精度位数（Effective Bits）**：
   $$\eta_i = \frac{|y_i - s_{\text{exact}, i}|}{\sum_{k=0}^{K-1} |a_{i,k} b_{i,k}| + |c_i|}, \qquad \text{EffBits} = -\log_2\big(P_{99.9}(\eta)\big)$$
   该指标以输入乘积及初值的绝对值之和作为分母，彻底规避零分母爆炸，剥离了输入病态程度干扰，能够直接、灵敏地反映硬件内部累加器的实际有效保留位宽。

基于上述指标，自研点积单元与 NVIDIA B200 处于**“同一精度层级”**的自动化判定约束定义为：在满足特殊值 100% 一致与定点零误差的前提下，常规及真实模型桶满足 $\text{Rel-}L_2(\text{DUT}) \le 1.25 \times \text{Rel-}L_2(\text{B200})$（即 $\Delta\text{SQNR} \ge -2\text{ dB}$）且 `AllClose` 通过率差距不超过 $0.1\%$；压力桶满足 $P_{99.9}(\eta_{\text{DUT}}) \le 1.25 \times P_{99.9}(\eta_{\text{B200}})$（有效精度位数差距 $\le 0.32\text{ bit}$）。对于 B200 不支持的 `HiF4` 格式，则以 MPFR Golden 为真值，要求其特殊值 100% 通过且在 `real_qwen3_8b` 负载上的 SQNR 不低于同为 4-bit 的 B200 `NVFP4` 实测基准。

### 5.2 NVIDIA B200 纯 `tcgen05` 实测基准汇总

在单卡 NVIDIA B200（`sm_100a`，驱动版本 `620.70.06`，CUDA `12.8.1`，CUTLASS `v4.5.1`）上运行纯单指令 `tcgen05` 内核采集得到的 11 种格式实测精度基准如表 3 所示（完整分桶数据见 `reports/b200_baseline.md`）。

| 数据格式 | 原生 $K$ | SASS 指令（谓词） | 特殊值桶通过率 | Qwen3-8B `SQNR` | Qwen3-8B `P99.9 ULP` | Qwen3-8B `EffBits` | `swamping` `EffBits` | `wide_scale` `EffBits` |
| :--- | ---: | :--- | :---: | ---: | ---: | ---: | ---: | ---: |
| `tf32` | 8 | `UTCHMMA (UPT)` | 100.00% | 146.21 dB | 2.0 | 22.72 b | 22.54 b | - |
| `fp16` | 16 | `UTCHMMA (UPT)` | 100.00% | 144.90 dB | 4.0 | 22.43 b | 22.33 b | - |
| `bf16` | 16 | `UTCHMMA (UPT)` | 100.00% | 144.94 dB | 4.0 | 22.43 b | 22.26 b | - |
| `mxfp8_e4m3` | 32 | `UTCQMMA (UPT)` | 100.00% | 150.10 dB | 1.0 | 23.40 b | 22.28 b | 22.99 b |
| `mxfp8_e5m2` | 32 | `UTCQMMA (UPT)` | 100.00% | 150.09 dB | 1.0 | 23.39 b | 22.23 b | 23.15 b |
| `mxfp6_e3m2` | 32 | `UTCQMMA (UPT)` | 100.00% | 152.80 dB | 1.0 | 23.72 b | 22.36 b | 22.63 b |
| `mxfp6_e2m3` | 32 | `UTCQMMA (UPT)` | 100.00% | 157.63 dB | 1.0 | 24.06 b | 22.36 b | 22.13 b |
| `mxfp4_e2m1` | 64 | `UTCOMMA (UPT)` | 100.00% | 164.94 dB | 1.0 | 24.17 b | 23.19 b | 23.38 b |
| `nvfp4_e2m1` | 64 | `UTCOMMA.4X (UPT)` | 100.00% | 162.43 dB | 1.0 | 24.09 b | 23.14 b | 23.26 b |
| `int8` / `uint8` | 32 | `UTCIMMA (UPT)` | 0 误差 | 0 误差 | 0.0 | 逐比特精确 | 0 误差 | - |

实测结果表明，在开启真实 `enable_input_d = 1` 的单指令 `tcgen05` 执行模式下，NVIDIA B200 在 `TF32 / FP16 / BF16 / MXFP8 / MXFP6` 通路的大数吃小数（`swamping`）有效精度集中在 **22.2~22.5 bit**，而在 `MXFP4 / NVFP4` 块浮点通路上约为 **23.1~23.4 bit**。该组实测包络为后续自研多精度点积单元的内部累加器位宽扫描与 PPA 优化提供了直接、客观且具备工业界参考价值的量化验收基线。
