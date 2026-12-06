# DP-Puzzle 芯片算力配比 DSE 建模方法论与设计规范

> **文档路径**：`ratio_dse/dse/doc/DSE_METHODOLOGY_AND_DESIGN.md`  
> **适用范围**：`ratio_dse/dse/` 硬件-负载联合设计空间探索（DSE）框架  
> **核心目标**：在严格等面积、等功耗约束下，将实测 DP 硬件 PPA、公式化模型 GEMM 拆解、标准化量化迁移范式与真实上下文 Trace 结合，为芯片架构师提供透明、可复现、跨模型可比的算力配比选型依据。

---

## 1. 为什么要做这套 DSE？（设计动机与定位）

在多精度 AI 芯片（同时支持 BF16 / MXFP8 / MXFP4）的设计中，单看单 DP 单元的面积与能效（pJ/MAC）无法直接回答芯片级选型问题，原因有三：

1. **纸面算力 $\neq$ 芯片有效算力**：加宽低精度维度（如从 `1:2:4` 扩到 `1:8:16`）会同步推高单 DP 面积与峰值功耗。在芯片总面积和供电/散热（TDP）红线恒定的条件下，宽配比会损失物理核数，并在高功耗精度模式下触发**暗硅（Dark Silicon）限核**。
2. **真实计算配比由模型结构与上下文分布共同决定**：稀疏注意力 MoE 模型（如 DeepSeek-V4.1）与传统稠密全注意力模型（如 Qwen3-8B）在长上下文真实请求下的三精度 FLOPs 占比截然不同，单一配比不可能在所有模型和所有阶段通吃。
3. **芯片流片周期长于模型量化演进周期**：芯片架构师面临两种典型战略抉择——选一颗“跨未来 2–3 年量化演进不踩大坑”的**均衡型芯片**，还是选一颗“非主场景保底 80%–90%、在目标低精度赛道打出显著增益”的**专精型芯片**。

因此，本 DSE 框架的设计原则是：**主模型保持极简（核心物理参数仅 $\alpha, \beta$，零魔法经验系数），输入数据全部源自实测综合/功耗与公式化模型拆解，输出层提供多口径透明评价而非强行拍板。**

---

## 2. 硬件系统算力建模（面积 + 功耗双约束）

### 2.1 实测 PPA 输入来源
硬件数据全部源自同工艺角（TSMC N12, TT, 0.7 V, 85 °C, 1 GHz, ICG 开启）下的 Design Compiler 与 Power Compiler 实测结果（[hw/lab/dp_ratios_1ghz/2026-12-04-v1/data.csv](../../../hw/lab/dp_ratios_1ghz/2026-12-04-v1/data.csv)），由 `build_dp11_inputs.py` 自动导出两类实现路线：
- **K-扩展（`dp11_k_ext.csv`，11 种配比）**：单 DP 内部加宽 $K$ 维度，共享后端累加与输出逻辑（`1:2:4`、`1:2:6/8/12/16`、`1:4/6/8:4`、`1:4:8`、`1:6:12`、`1:8:16`）。
- **N-扩展（`dp11_kn_ext.csv`，额外 9 种对照）**：以 `dp_top` 为基础，并联独立低精度单元（`e64` / `q32` / `q32e64`）。运行某精度 $p$ 时，支持该精度的子单元计入活动功耗，其余子单元计入空闲静态功耗 $P_{\text{idle}}$。

### 2.2 等面积约束 $\rightarrow$ 物理核数 $N_{\text{phys}}$
设基线配比（`1:2:4`）拥有 $N_0$ 个计算核（默认 36 核），每核由 `arrays_per_core × array_m × array_n` 个 DP 组成（默认 $D = 4 \times 8 \times 8 = 256$），DP 阵列占单核总面积的比例为 $\alpha \in (0, 1]$（默认 `0.327`）。固定单核非阵列外围面积不变，记候选单 DP 面积比 $r_j = A_j / A_{\text{base}}$，则总芯片计算面积预算恒定下可部署的物理核数为：
$$N_{\text{phys},j}(\alpha) = \left\lfloor \frac{N_0}{1 + \alpha (r_j - 1)} \right\rfloor$$

### 2.3 等功耗约束 $\rightarrow$ 精度相关开启核数 $N_{\text{act}}$
- **基准定义与合理性**：芯片供电网络（PDN/VRM）与散热封装（TDP）必须按基线芯片**最坏持续功耗**（即 `1:2:4` 全核满载运行最高功耗精度 MXFP8）设计：
  $$P_{\text{ref}} = N_0 \cdot D \cdot \max_{p \in \{\text{BF16, MXFP8, MXFP4}\}} P_{\text{on},\text{base},p}$$
- **动态功耗墙限核**：给定阵列功耗预算倍率 $\beta > 0$（$\beta=1$ 为严格等功耗，$\beta > 1$ 对应散热/供电放宽），运行精度 $p$ 时未开启核仍计入空闲功耗 $P_{\text{idle},j}$，最大开启整核数为：
  $$N_{\text{act},j,p}(\alpha, \beta) = \max\!\left(0,\ \min\!\left(N_{\text{phys},j},\ \left\lfloor \frac{\beta P_{\text{ref}}/D - N_{\text{phys},j} P_{\text{idle},j}}{P_{\text{on},j,p} - P_{\text{idle},j}} \right\rfloor\right)\right)$$
- **物理等价性**：在固定标称电压（0.7 V）下，动态功耗与算力均与 $N_{\text{act}} \cdot f$ 呈线性关系，因此“定频限核”与“全核等比例降频”给出的有效算力近似等价，且无需外推多电压 DVFS 曲线。
- **未开启核静态功耗（`idle_mw`）的可忽略性验证**：在最新 12-04 的 11 配比实测数据下，最大漏电单 DP（`1:8:16`）的静态功耗仅占活动功耗的 **0.82%**，空闲核静态功耗总计不足阵列总预算的 **0.9%**；经实测验证，将 `idle_mw` 置 0（物理上对应核级 Power Gating 断电）与保留实测 `static_mw` 相比，**11 种配比 × 3 种精度的全部 33 个开启核数完全一致（零差异）**。代码现支持 `idle_mw` 缺省为 `0`，同时保留实测值兼容原有校验。

### 2.4 芯片有效绝对算力（TFLOPS）
$$R_{j,p}(\alpha, \beta) = N_{\text{act},j,p}(\alpha, \beta) \cdot D \cdot K_{\text{native},j,p} \cdot \frac{2 f_j}{\text{II}_j}$$
对比基准 `1:2:4` 的三精度有效算力倍率（`BF16_gain`, `MXFP8_gain`, `MXFP4_gain`），可直接在纯硬件层诊断“某配比是否因暗硅而未拿到真实算力收益”。

---

## 3. 模型负载建模与标准化算子分类

### 3.1 公式驱动的负载生成（而非写死 FLOPs）
模型计算量坚持**“输入模型结构参数 $\rightarrow$ 公式实时解析 $\rightarrow$ 真实 Trace 加权”**的主路径：
1. **专用复杂架构解析器（`deepseek_v41.py`）**：精确建模 Encoder/Decoder 分段、KV/Indexer 层间复用、SWA 滑窗与 CSA2 稀疏 TopK 可见位置对数。
2. **通用 Transformer / MoE 解析器（`generic_model.py`，`arch: "transformer"`）**：用户仅需提供超参 JSON（层数、隐藏维、GQA 头数、FFN/MoE 维度与原生精度），自动按稠密 GEMM ($2MNK$) 与因果注意力 ($L(L+1)/2$) 生成任意上下文长度 $L$ 的算子账本，并自动打上标准角色标签。
3. **声明式核心 GEMM 模板（`generic_model.py`，`arch: "gemm_template"`，推荐用于复杂异构模型）**：抓大放小、只拆解占主体计算量的核心 GEMM（同角色、同精度、同公式的对称矩阵乘可合并为 1 行），每个算子仅需声明 `name`、`role`、`precision`、`layers`、`formula`（`dense` / `fixed_dense` / `causal_attn` / `swa_attn` / `sparse_attn`）及维度参数，系统按 Trace 分桶上界（`upper_edge`）实时计算全部上下文的 FLOPs。
   - **实测保真度验证**：以 [deepseek_v41_simplified.json](../inputs/deepseek_v41_simplified.json)（仅 11 行核心算子，含 `index_full_qk`）对照 8,294 行完整详细账本，Trace 加权总计算量误差仅 **`-3.9%`**（BF16 `-0.2%`、FP8 `-5.3%`、FP4 `-0.1%`，1M 上下文 FP4 误差 `0.0%`），在降低一个数量级建模复杂度的同时保持了高保真度。
   - **内置 5 种标准计算公式（`formula`）**：

     | `formula` | $M$ / 位置对数与 $L$ 的关系 | 典型适用算子 |
     |---|---|---|
     | `dense` | 线性 $\propto L$（$M = L \times \text{token\_mult}$） | QKV/O 投影、Dense MLP、MoE Experts、DeltaNet 投影 |
     | `fixed_dense` | 常量 $\propto 1$（固定 `m`） | Prefill 末尾 `lm_head` |
     | `causal_attn` | 二次方 $\propto L^2$（$U = \frac{L(L+1)}{2\cdot\text{kv\_compress}}$） | 全因果注意力、压缩 KV 的 `index_full_qk` / `qsa_block_indexer` |
     | `swa_attn` | 滑窗 $\propto L \cdot W$ | 滑窗注意力（SWA） |
     | `sparse_attn` | 稀疏 TopK $\propto L \cdot K$ | 全局稀疏注意力（Global / CSA2 / QSA） |
4. **外部算子账本导入（`operator_ledger` CSV，备用接口）**：用于直接接入 PyTorch Profiler 导出或非 Transformer 模型明细。

所有算子 FLOPs 按真实请求长度直方图（`trace` CSV：`input_tokens, requests`）加权，反映真实线上业务中短/中/长上下文的混合负载比例。

### 3.2 标准化 GEMM 算子分类体系（Role Taxonomy）
不同模型的算子命名各异（如 `mlp.gate` vs `moe.routed.gate`，`q_proj` vs `q_down/q_up`，`attn.qk` vs `swa.qk/csa2.qk`）。为了使量化迁移规则**跨模型统一、消除逐模型定制的主观性**，模型输入侧应将所有主要 GEMM 算子归入 **5 个标准功能角色**：

| 标准角色 (`role`) | 典型算子示例 | 量化敏感度 | 在迁移范式中的定位 |
|---|---|---|---|
| **`ffn_routed`** | Dense `mlp.{gate,up,down}`、MoE `routed.{gate,up,down}` | **最低** | 计算量占比大、稀疏/冗余度高，**最先迁入 FP8/FP4** |
| **`ffn_shared`** | MoE `shared.{gate,up,down}` | **较低** | 全 token 共享，容忍度略低于 routed experts，**次先迁入 FP4** |
| **`attn_proj`** | `q/k/v/o_proj`、`q_down/q_up/o_final/o_group` | **中等** | 线性投影层，受激活离群值影响大于 MLP，**在 FFN 后迁入 FP4** |
| **`attn_core`** | `attn.{qk,pv}`、`swa.{qk,pv}`、`csa2.{qk,pv}` | **高** | Softmax 指数放大 $QK^\top$ 误差且 $PV$ 动态范围极偏，**长期保 BF16/FP8，最后才迁 FP4** |
| **`head_ctrl`** | `lm_head`、`moe.router`、`indexer` 等 | **极高 / 架构相关** | `lm_head` 通常保 BF16/FP32；`router` 视架构可为 FP32/BF16 或 FP8（如部分 DeepSeek 实现），**默认保持原生精度** |

---

## 4. 量化迁移的文献依据与固定范式

### 4.1 文献与工业界实践依据
上述敏感度分级并非主观臆测，而是基于以下主流研究与工程实测：
1. **DeepSeek-V3（DeepSeek-AI, 2024）**：采用混合精度框架，MoE Experts 与主体线性投影使用细粒度分块 FP8（$128\times 128$ / $1\times 128$），而 Embedding、LM Head 与核心 Attention 敏感操作保留更高精度；同时不同版本/实现中 Router 可在高精度或 FP8 下运行。
2. **NVIDIA NVFP4 / Blackwell FP4 量化研究（NVIDIA, 2025）**：在 Llama/Qwen/DeepSeek 的 4-bit 评估中证实，MLP 线性层对 FP4 压缩容忍度最高，是 FP4 加速的首选；Attention 投影与 $QK^\top$+Softmax 因激活离群值与指数误差放大效应显著更敏感，主流配方将 Attention 块保留在 FP8/BF16。
3. **SageAttention2（ICML 2025）与 SageAttention3（NeurIPS 2025）**：系统剖析了 $QK^\top$ 通道离群值与 $PV$ 概率矩阵动态范围偏斜问题；SageAttention2 采用 INT4 $QK$ + FP8 $PV$，SageAttention3 借助 $1\times 16$ 微缩放 FP4 与两级量化才将 $QK^\top/PV$ 推至 FP4，且仍建议高精度需求场景保留 FP8 Attention。

### 4.2 标准化量化迁移固定范式（Canonical Migration Protocol）
给定任意模型及其**原生发布态（P0）**，按敏感度由低到高依次推进，并遵循**单调降精度原则**（若某算子在 P0 原生精度已低于目标阶段精度，则保持其更低原生精度，不反向回退）：

| 阶段 | `ffn_routed` | `ffn_shared` | `attn_proj` | `attn_core` | `head_ctrl` | 现实部署语义 |
|---|---|---|---|---|---|---|
| **P0 (原生态)** | Native | Native | Native | Native | Native | 模型官方原始发布精度（如 Qwen3-8B 全 BF16；DeepSeek-V4.1 原生 FP8/BF16） |
| **P1 (主流 FP8)** | FP8 | FP8 | FP8 | BF16 (或 Native) | Native | 当前推理框架（vLLM/SGLang/TRT-LLM）最稳妥的线上 FP8 部署态 |
| **P2 (全 FP8)** | FP8 | FP8 | FP8 | **FP8** | Native | 启用 FP8 FlashAttention，解决长上下文注意力瓶颈 |
| **P3 (混合 FP4)** | **FP4** | **FP4** | FP8 | FP8 | Native | 下一代主流：对量化最鲁棒的 FFN/MoE 率先切换至 FP4 |
| **P4 (全线性 FP4)** | FP4 | FP4 | **FP4** | FP8 | Native | 全部线性层 FP4，主注意力保留 FP8 保精度（最现实的近期终局） |
| **P5 (远期全 FP4)** | FP4 | FP4 | FP4 | **FP4** | Native | 远期终局：借助微缩放 FP4（如 SageAttention3）实现主注意力 FP4 |

> **单场景 vs 多场景模式**：
> - **固定部署选型（单场景）**：若用户只想针对当前确定的某一种量化部署配置选芯片，仅需在模型 JSON 填好目标精度，或在命令行指定 `--scenarios P3` 即可，不做多场景演进。
> - **跨代芯片选型（多场景）**：联合评估 P1–P4（或 P0–P5），衡量芯片在未来 2–3 年量化演进中的稳健性。

---

## 5. 用户输入文件格式规范

运行一次完整 DSE 只需提供 4 份结构化输入（通过 `study.json` 索引）：

1. **硬件 PPA 表（`hardware` CSV）**  
   必填列：`ratio, top, area_um2, h_native, q_native, e_native, bf16_total_mw, mxfp8_e4m3_total_mw, mxfp4_e2m1_total_mw, idle_mw, frequency_hz, ii_cycles`（可选 `ext_type` 标注 `baseline/k_ext/n_ext`）。
2. **模型负载输入（二选一）**  
   - **模型参数 JSON（推荐）**：`generic_model.py`（`"arch": "transformer"`）或 `deepseek_v41.py` 对应的结构 JSON。
   - **或 `operator_ledger` CSV**：必填 8 列 `context, phase, segment, layer_id, batch, kernel, precision, flops`（同一 `context` 连续存放，`(segment, layer_id, kernel)` 唯一，`precision ∈ {BF16, FP8, FP4, FP32}`）。
3. **算子分类与迁移表（`migrations.json`）**  
   - `groups`：将模型中的具体 `kernel` 名映射到上述标准角色（`ffn_routed`, `ffn_shared`, `attn_proj`, `attn_core`）。
   - `scenarios`：按继承链定义各阶段的 `changes`。
4. **真实请求 Trace（`trace` CSV）**  
   必填 2 列：`input_tokens, requests`（正整数），覆盖各上下文长度的真实请求频次。

---

## 6. 联合评估方法与评价标准（`evaluate.py` & `budgets.py`）

### 6.1 单请求计算时间与 Trace 加权
对场景 $s$、上下文长度 $L$，将三精度总 FLOPs 分别除以芯片有效吞吐 $R_{j,p}$ 求和：
$$T_j(s, L) = \sum_{p \in \{\text{BF16, MXFP8, MXFP4}\}} \frac{W_{s,L,p}}{R_{j,p}}$$
再按 Trace 频率 $w_L$ 加权得到场景期望耗时 $\bar{T}_j(s) = \sum_L w_L T_j(s, L)$，相对基线 `1:2:4` 的加速比为 $\text{Speedup}_j(s) = \bar{T}_{\text{base}}(s) / \bar{T}_j(s)$。

### 6.2 多口径评价标准（消除单一主观权重偏差）
为全面刻画不同芯片战略定位，`evaluate.py` 在 `summary.md` 中同步输出 **4 个互补指标**：

| 指标 | 数学定义 | 适用决策视角 |
|---|---|---|
| **时间加权 `All`** | $\bar{T}_{\text{base}}(\text{All}) / \bar{T}_j(\text{All})$，其中 $\bar{T}_j(\text{All}) = \sum_s \gamma_s \bar{T}_j(s)$ | 衡量总机时吞吐（耗时越长的场景自然权重越大） |
| **几何平均 `Geomean`** | $\left(\prod_s \text{Speedup}_j(s)\right)^{1/|S|}$ | 消除各场景绝对耗时量级差异，赋予每个阶段平等话语权 |
| **最小最大遗憾 `Max Regret`** | $\max_s \left(1 - \frac{\text{Speedup}_j(s)}{\max_k \text{Speedup}_k(s)}\right)$ | **零主观权重**；选出跨所有演进阶段“离当时最优解差距最小、绝不踩坑”的最均衡芯片 |
| **带底线专精峰值（Constrained Peak）** | $\max_j \max_s \text{Speedup}_j(s),\ \text{s.t.}\ \min_s \text{Speedup}_j(s) \ge \tau$ | 选出“在所有非主场景保底 80%/90%，在目标低精度赛道打出最高增益”的差异化专精芯片 |

### 6.3 精确二维预算空间扫描（`budgets.py`）
在 $\alpha \in [0.25, 0.50],\ \beta \in [1.0, 2.0]$ 平面上，程序解析求解所有导致物理核数或开启核数跳变的精确临界事件（`area_events` 与 `power_intervals`），无采样误差地统计各配比在不同预算区间的胜出份额与加速比，用于检验结论对面积与功耗边界条件的鲁棒性。

---

## 7. 跨 5 大代表模型的统一实证分析与架构启示（Insights）

在统一最新 12-04 实测 11 配比 1 GHz 数据（`dp11_k_ext.csv`）、统一 `P0–P5` 标准量化迁移协议（`migrations_canonical.json`）与同一份真实 Prefill Trace（`agent_first_histogram.csv`，`upper_edge` 分桶）下，我们对横跨三代架构的 5 个代表性开源大模型进行了固定点（$\alpha=0.327, \beta=1.0$）与二维预算扫描（$\alpha\in[0.25,0.50],\ \beta\in[1.0,2.0]$）实验：

### 7.1 5 大模型横向对比总表（$\alpha = 0.327$，统一 `P0–P5`）

| 模型（按注意力稀疏度递增） | 架构与原生精度 | 固定点 ($\beta=1$) `All` / `Geomean` 最优 | `Minimax Regret` 最优 | `1:4:8` 表现 (`All` / `GM` / `Regret`) | $\beta \in [1.0, 2.0]$ 扫描最优演进轨迹 |
|---|---|---|---|---|---|
| **Qwen3-32B** | 64 层同构 Dense，全注意力，原生 BF16 | `1:2:4` (1.00×) / **`1:4:8`** (1.03×) | **`1:4:8`** (20.6%) | 0.93× / **1.03×** / **20.6%** | `[1.0,1.2)`: `1:2:4` $\rightarrow$ `[1.2,2.0)`: **`1:4:4`** (1.02–1.08×) |
| **Qwen3-235B-A22B** | 94 层同构 MoE，全注意力，原生 BF16 | `1:2:4` (1.00×) / **`1:4:8`** (1.03×) | **`1:4:8`** (20.6%) | 0.93× / **1.03×** / **20.6%** | `[1.0,1.2)`: `1:2:4` $\rightarrow$ `[1.2,2.0)`: **`1:4:4`** (1.02–1.08×) |
| **gpt-oss-120b** | 36 层 MoE，18 SWA + 18 Full，**原生 MXFP4+BF16** | `1:2:4` (1.00×) / **`1:4:8`** (1.04×) | **`1:2:8`** (19.4%) | 0.94× / **1.04×** / 20.6% | `[1.0,1.2)`: `1:2:4` $\rightarrow$ `[1.2,2.0)`: **`1:4:8`** (1.02–1.07×) |
| **Qwen4-35B-A3B** | 40 层 MoE，**30 DeltaNet + 10 QSA**，原生 BF16/FP8 | **`1:4:8`** (1.02×) / **`1:4:8`** (1.08×) | **`1:4:8`** (**15.2%**) | **1.02×** / **1.08×** / **15.2%** | `[1.0,1.6)`: **`1:4:8`** (1.07–1.31×) $\rightarrow$ `[1.6,2.0)`: **`1:6:12`** (1.30–1.36×) |
| **DeepSeek-V4.1-Flash** | 11 行稀疏 MoE 模板，**原生 FP8+BF16+FP4** | **`1:4:8`** (1.13×) / `1:8:16` (1.20×) | `1:8:16` (17.6%) | **1.13×** / 1.19× / 20.6% | `[1.0,1.2)`: **`1:4:8`** (1.18–1.26×) $\rightarrow$ `[1.2,1.4)`: **`1:6:12`** $\rightarrow$ `[1.4,2.0)`: **`1:8:16`** (1.48–1.74×) |

### 7.2 核心架构启示（Insights）

1. **Insight 1 — 功耗墙是比面积更强的第一主导约束**：在所有 5 个模型上，最优配比对面积占比 $\alpha \in [0.25, 0.50]$ 均呈高度稳定（水平条带），而主要由功耗墙倍率 $\beta$ 决定。在严格等功耗（$\beta=1$）下，宽配比（如 `1:8:16`）的 MXFP8 开启核数被压到仅剩 10/21 核，导致纸面算力严重折损；只有当 $\beta$ 放宽解锁暗硅后，宽配比优势才能释放。
2. **Insight 2 — `1:4:8` 是跨代际模型的“最大公约数（通用甜点）”**：在 5 个横跨 Dense、标准 MoE、原生 MXFP4 MoE、线性+稀疏 MoE 和全稀疏 MoE 的模型中，`1:4:8` 在其中 **4 个模型拿下 Geomean 第一**、**3 个模型拿下 Minimax Regret 第一**、并在 **Qwen4 与 DeepSeek-V4.1 上同时拿下时间加权 `All` 第一**。对于需要兼顾多代模型的通用 AI 芯片，`1:4:8` 是当前 12 nm 实测 PPA 下最稳健的选型。
3. **Insight 3 — 注意力稀疏化程度直接决定了最优算力配比的演进阶梯**：随着大模型注意力机制从“纯全注意力 $O(L^2)$”（Qwen3）$\rightarrow$ “交替 SWA + 全注意力”（`gpt-oss-120b`）$\rightarrow$ “线性 DeltaNet + 稀疏 QSA”（Qwen4）$\rightarrow$ “全稀疏 + FP4 Indexer”（DeepSeek-V4.1）演进，长上下文下的计算重心持续从 BF16/FP8 向 FP4 转移，推动芯片在 $\beta$ 放宽后的最优配比沿 **`1:4:4` $\rightarrow$ `1:4:8` $\rightarrow$ `1:6:12` $\rightarrow$ `1:8:16`** 清晰阶梯跃迁。
4. **Insight 4 — “固定高/中精度辅助算子”会封杀极端偏科配比**：在 Qwen4-35B-A3B 中，由于 10 层 `qsa_block_indexer` 始终以 FP8 运行且随 $L^2$ 增长，即使进入全 FP4 的 P5 阶段，极端偏科 FP4 而压低 FP8 的 `1:2:16` 依然无法胜出，反而是同步扩展 FP8/FP4 的 `1:8:16`（1.29×）和 `1:4:8`（1.23×）表现最佳。这说明在真实大模型中，**放弃 FP8 换取极端 FP4（`1:2:12 / 1:2:16`）或放弃 FP4 换取极端 FP8（`1:6:4 / 1:8:4`）都是脆弱设计**，均衡比例扩展家族（`1:4:8 / 1:6:12 / 1:8:16`）才具有长期生命力。
5. **Insight 5 — K-扩展在同预算下全面优于 N-扩展**：对比 `dp11_kn_ext.csv` 中同配比的 K-扩展（单 DP 共享后端）与 N-扩展（并联独立低精度单元 `e64 / q32 / q32e64`），K-扩展因共享累加归约与输出路径而具备更低的单位算力面积与动态功耗，在面积功耗双约束下可开启更多有效核，综合加速比全面领先 N-扩展。
