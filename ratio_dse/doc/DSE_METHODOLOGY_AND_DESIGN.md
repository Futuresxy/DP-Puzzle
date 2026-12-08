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

因此，本 DSE 框架采用**“三层解耦、评价统领”**的总体架构：
1. **底层一：带面积与功耗限的硬件有效算力模型（`chip.py`）**——输入 12 nm 实测单 DP PPA、单核阵列配置与 $(\alpha, \beta)$ 预算，输出各配比在暗硅限核后的三精度真实有效算力 $R_{j,p}$。
2. **底层二：真实 Trace 驱动的大模型多精度 GEMM 负载模型（`generic_model.py` / `workload.py`）**——输入声明式核心 GEMM 模板或同构超参 JSON、真实 Prefill 请求长度分布（Trace）与标准化 6 档单调迁移协议（`P0–P5`），输出各场景的三精度期望计算量 $W_{s,L,p}$。
3. **顶层统领：去等权偏见的多场景评价模型（`evaluate.py` / `plot_multi_model.py`）**——将硬件算力与模型计算量耦合为逐场景加速比，摒弃有偏的等权时间平均，通过 **Geomean**、**Minimax Regret（均衡抗风险）** 与 **带保底红线的专精峰值（一技之长）** 统领芯片选型分析，并支持单场景定制与多场景演进两种模式。

```mermaid
flowchart TB
    HW["底层一：带面积/功耗限的硬件算力模型<br/>(chip.py: 11配比实测PPA + α,β → 暗硅限核 R_j,p)"]
    WL["底层二：真实Trace大模型多精度GEMM负载模型<br/>(generic_model.py + workload.py: JSON模板 + Trace + P0–P5 → W_s,L,p)"]
    EV["顶层统领：去等权偏见的多场景评价模型<br/>(evaluate.py + plot_multi_model.py)"]
    OUT1["均衡抗风险选型<br/>(Minimax Regret: R4% / R5%, GM)"]
    OUT2["带底线一技之长选型<br/>(Pareto Frontier: Floor ≥ 90% / 80%)"]
    OUT3["二维预算鲁棒性相图<br/>(5×5子格 Minimax Regret α-β Map)"]

    HW --> EV
    WL --> EV
    EV --> OUT1
    EV --> OUT2
    EV --> OUT3
```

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
- **基准定义与为什么不需要单独引入非阵列功耗占比**：设整芯总 TDP 扣除芯片级固定外围功耗（HBM PHY、NoC、I/O）后，留给计算阵列的功耗上限以基准 `1:2:4` 全核满载运行最高功耗精度（MXFP8）的峰值功耗为锚点（$P_{\text{base}}^{\max} = \max_{p'} P_{\text{on},\text{base},p'}$）。在总 TDP 与外围功耗包络固定时，非阵列功耗占比在减法中自然消去，阵列实际可用的功耗预算由倍率 $\beta > 0$ 唯一表征（$\beta = 1$ 为严格等功耗，$\beta > 1$ 对应散热/供电放宽或小幅 DVFS 带来的等效功耗余量）。
- **精简功耗限核公式（核级断电门控假设）**：由于 12 nm 实测单 DP 静态功耗不足活动功耗的 **0.85%**（最大漏电 `1:8:16` 仅占 0.82%），在核级电源门控（Power Gating）下未激活核静态漏电可忽略，每核 DP 数 $D$ 在分子分母中自然约去，开启核数化简为：
  $$N_{\text{act},j,p}(\alpha, \beta) = \min\!\left(N_{\text{phys},j}(\alpha),\ \left\lfloor \beta \cdot N_0 \cdot \frac{P_{\text{base}}^{\max}}{P_{\text{on},j,p}} \right\rfloor\right)$$
  经实测核验，该化简公式与计入实测静态功耗相比，**11 种配比 × 3 种精度的全部 33 个开启核数 100% 完全一致（零差异）**。
- **物理等价性与 DVFS 覆盖**：在固定标称电压（0.70 V）下，动态功耗与算力均与 $N_{\text{act}} \cdot f$ 成线性关系，因此“定频限核”与“全核定压降频”数学等价；在 12 nm 受 SRAM $V_{\min} \approx 0.60\text{ V}$ 限制的现实下，小幅降压降频（DVFS）可释放约 25%–35% 的等效功耗余量，已自然被 $\beta \in [1.2, 1.4]$ 的扫描区间涵盖，无需编造多电压外推曲线。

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

## 5. 用户输入文件格式规范与模型库索引

运行一次完整 DSE 只需提供 4 份结构化输入（通过 `study*.json` 索引）：

1. **硬件 PPA 表（`hardware` CSV）**  
   必填列：`ratio, top, area_um2, h_native, q_native, e_native, bf16_total_mw, mxfp8_e4m3_total_mw, mxfp4_e2m1_total_mw, frequency_hz, ii_cycles`（`idle_mw` 可选，缺省为 `0` 对应核级断电门控；`ext_type` 可选）。最新 12-04 11 配比 K-扩展表为 [inputs/dp11_k_ext.csv](../inputs/dp11_k_ext.csv)。
2. **模型负载输入（三选一）**  
   - **同构模型超参 JSON（`"arch": "transformer"`）**：如 [qwen3_32b.json](../inputs/qwen3_32b.json)、[qwen3_235b_a22b.json](../inputs/qwen3_235b_a22b.json)。
   - **声明式核心 GEMM 模板 JSON（`"arch": "gemm_template"`，推荐用于复杂异构模型）**：如 [deepseek_v41_simplified.json](../inputs/deepseek_v41_simplified.json)、[gpt_oss_120b.json](../inputs/gpt_oss_120b.json)、[qwen4_35b_a3b.json](../inputs/qwen4_35b_a3b.json)。
   - **外部算子账本 CSV（`operator_ledger`，备用）**：8 列 `context, phase, segment, layer_id, batch, kernel, precision, flops`。
3. **标准化迁移协议（`migrations_canonical.json`）**  
   全模型共用同一份 [inputs/migrations_canonical.json](../inputs/migrations_canonical.json)（`match_by: "role"`、`monotonic: true`，按 5 类标准角色控制 `P0–P5` 单调降精度）。
4. **真实请求 Trace（`trace` CSV）**  
   必填 2 列：`input_tokens, requests`（[inputs/agent_first_histogram.csv](../inputs/agent_first_histogram.csv)，2,047 条真实请求，按 1K–1M 共 11 档上界加权）。

---

## 6. 顶层评价模型：去等权偏见的多口径分析（`evaluate.py` & `plot_multi_model.py`）

### 6.1 单请求计算时间与 Trace 加权
对场景 $s$、上下文长度 $L$，将三精度总 FLOPs 分别除以芯片有效吞吐 $R_{j,p}$ 求和，并按 Trace 频率 $w_L$ 加权得到单场景期望耗时与加速比：
$$\bar{T}_j(s) = \sum_{L} w_L \sum_{p \in \{\text{BF16, MXFP8, MXFP4}\}} \frac{W_{s,L,p}}{R_{j,p}}, \qquad \text{Speedup}_j(s) = \frac{\bar{T}_{\text{base}}(s)}{\bar{T}_j(s)}$$

### 6.2 摒弃等权 `All`，确立三类无偏评价标准
对演进阶段的耗时直接取等权算术平均（`All`）会天然偏袒单请求耗时最长的早期低效阶段（如全 BF16 的 P0），缺乏客观物理意义。因此本框架以以下 **3 类无偏指标** 为核心评价标准，并同时在**近期现实演进（`P0–P4`，排除遥远的全 FP4 注意力）**与**全周期演进（`P0–P5`）**两个视野下联合评估：

| 指标 | 数学定义 | 统领的芯片决策视角 |
|---|---|---|
| **几何平均加速比（`GM`）** | $\left(\prod_{s\in\mathcal{S}} \text{Speedup}_j(s)\right)^{1/|\mathcal{S}|}$ | 消除各阶段绝对耗时量级差异，赋予每个阶段平等的相对收益权衡 |
| **最小最大遗憾（`Minimax Regret`：`R4% / R5%`）** | $\max_{s\in\mathcal{S}} \left(1 - \frac{\text{Speedup}_j(s)}{\max_k \text{Speedup}_k(s)}\right)$ | **零主观权重**；选出跨未来演进“离当时最优解差距最小、绝不踩大坑”的**均衡抗风险芯片** |
| **带底线专精峰值（`Constrained Specialist`）** | $\max_j \max_{s\in\mathcal{S}} \text{Speedup}_j(s),\ \text{s.t.}\ \min_{s\in\mathcal{S}} \text{Speedup}_j(s) \ge \tau$ | 在保证非主场景最多落后 10%（$\tau=90\%$）或 20%（$\tau=80\%$）的前提下，选出目标赛道大幅领先的**一技之长芯片** |

### 6.3 出版级多模型可视化套件（`plot_multi_model.py`）
执行 `python3 plot_multi_model.py` 可一键生成 4 张符合 DAC 2027 论文规范的矢量 PDF 与高清 PNG（输出在 `results-multi-model/`，并已同步至 `paper/middle_paper/figures/`）：
1. **`fig1_hardware_budget.{pdf,png}`**：暗硅限核 + 无功耗墙理想算力（虚线） vs 功耗墙实际算力（实心）对比。
2. **`fig2_pareto_strategy.{pdf,png}`**：`P0–P4` 与 `P0–P5` 帕累托前沿（最差场景保底 vs 峰值增益，标出 80%/90% 阴影区与 Minimax Regret 星标）。
3. **`fig3_alpha_beta_minimax.{pdf,png}`**：5 大模型并排的 $(\alpha, \beta)$ Minimax Regret 二维相图（零主观权重，5×5 子格多数表决平滑）。
4. **`fig4_scenario_heatmap.{pdf,png}`**：3 大代表架构 `P0–P5` 热力图 + 右侧统一无偏评价列（`GM`、`R4%`、`R5%`）。

---

## 7. 跨 5 大代表模型的统一实证分析与架构启示（Insights）

在统一最新 12-04 实测 11 配比 1 GHz 数据（`dp11_k_ext.csv`）、统一 `P0–P5` 标准迁移协议（`migrations_canonical.json`）与同一份真实 Prefill Trace 下，5 大代表模型的无偏评价汇总如下（$\alpha=0.327, \beta=1.0$）：

### 7.1 5 大模型无偏评价总表（去等权 `All`）

| 模型（按注意力稀疏度递增） | 近期 `P0–P4` 最均衡 (`R4%`) | 全周期 `P0–P5` 最均衡 (`R5%`) | `GM` 最优 | 90% 底线专精 (`P0–P5`) | 80% 底线专精 (`P0–P5`) |
|---|---|---|---|---|---|
| **Qwen3-32B**（稠密全注意力） | **`1:4:4`** (14%) | **`1:4:8`** (21%) | **`1:4:8`** (1.03×) | `1:2:6` (1.42×) | `1:2:12` (1.83×) |
| **Qwen3-235B-A22B**（同构 MoE） | **`1:4:4`** (14%) | **`1:4:8`** (21%) | **`1:4:8`** (1.03×) | `1:2:6` (1.42×) | `1:2:12` (1.83×) |
| **gpt-oss-120b**（MXFP4 + 交替 SWA） | **`1:4:4`** (14%) | **`1:2:8`** (19%) | **`1:4:8`** (1.04×) | **`1:2:8`** (1.72×) | `1:2:12` (1.83×) |
| **Qwen4-35B-A3B**（DeltaNet + QSA） | **`1:4:8`** (15%) | **`1:4:8`** (15%) | **`1:4:8`** (1.08×) | `1:2:6` (1.13×) | **`1:4:8`** (1.23×) |
| **DeepSeek-V4.1-Flash**（全稀疏 MoE） | **`1:6:12` / `1:4:8`** (8%) | **`1:8:16`** (18%) | **`1:8:16`** (1.20×) | **`1:2:8`** (1.72×) | `1:2:12` (1.83×) |

### 7.2 核心架构启示（Insights）

1. **Insight 1 — 功耗墙是主导配比跃迁的第一约束，面积占比在工程区间高度稳健**：在常见阵列面积占比 $\alpha \in [0.25, 0.40]$ 内，5 个模型的 Minimax Regret 相图均呈规整水平色带；随 $\beta$ 从 1.0 放宽至 2.0，暗硅解锁推动最优配比单调向更宽配置跃迁；仅当 $\alpha \to 0.45\text{–}0.50$ 时大面积 DP 核数折损才显现。
2. **Insight 2 — 注意力稀疏化驱动配比阶梯演进，`1:4:8` 是跨代际通用均衡甜点**：近期 `P0–P4` 下，全注意力模型收敛于 `1:4:4`，线性+稀疏（Qwen4）跃升至 `1:4:8`，全稀疏（DeepSeek-V4.1）跃升至 `1:6:12`；纳入全周期 `P0–P5` 后，全部 5 模型收敛于 `1:4:8 / 1:6:12 / 1:8:16` 均衡家族，其中 `1:4:8` 在 4 个模型拿下 `GM` 第一、在 3 个模型拿下 `R5%` 第一，并在 DeepSeek-V4.1 上全程几乎无损（`0.99×–1.50×`）。
3. **Insight 3 — “保底 80%–90% + 单点打穿”的一技之长选型清晰可量化**：允许最多落后 10%（$\ge 90\%$ 底线）时，近乎零暗硅的 **`1:2:8`** 是最强黑马（DeepSeek 与 `gpt-oss-120b` 保底 90%–92%，P4/P5 峰值 **1.51×–1.72×**）；放宽至 80% 底线时，**`1:2:12`** 在 4 个模型上以 81%–83% 底线换取 **1.83×** 极致 FP4 峰值（继续扩至 `1:2:16` 底线跌破 75%，性价比骤降）。
4. **Insight 4 — 固定中/高精度辅助算子封杀极端偏科配比**：如 Qwen4 中随 $L^2$ 增长的原生 FP8 块索引器使纯偏 FP4 的 `1:2:16` 在 P5 仅得 1.03×，而纯偏 FP8 的 `1:6:4 / 1:8:4` 在 P5 最大遗憾达 60%–65%，证明 FP8 与 FP4 协同扩展才是长期稳健之道。

---

## 8. 建模可信度、工业界印证与架构师选型建议

1. **为什么这套建模值得可信？**
   - **底座 100% 实测**：全部 11 种配比面积与功耗源自 12 nm 真实 RTL 综合与门级 SAIF 实测，零经验估算；
   - **聚焦主矛盾 + 乐观上界反证**：聚焦算力主导的 Prefill 阶段，避免 Decode/HBM 访存假设干扰；固定核内非阵列面积是对宽配比最有利的“乐观上界”，在此前提下宽配比仍被暗硅严重截断，进一步强化了结论的稳健性；
   - **极简模板高保真**：11 行 DeepSeek-V4.1 核心模板对照 8,294 行完整账本误差仅 `-3.9%`；
   - **无主观权重评价**：采用 Minimax Regret 与 80%/90% 保底帕累托前沿，并用 $(\alpha, \beta)$ 扫描验证参数边界。
2. **定量印证的工业界现实分化**：
   - 传统全注意力 + 近期 FP8 部署 $\rightarrow$ **`1:4:4`**（精准印证 **AWS Trainium3**）；
   - 传统负载保底 $\ge 90\%$ + FP4 一技之长 $\rightarrow$ **`1:2:8`**（精准印证 **华为昇腾 960PR**）；
   - 新一代稀疏/线性混合架构（Qwen4 / DeepSeek-V4.1）跨阶段抗风险 $\rightarrow$ 紧功耗 **`1:4:8`**、宽松功耗 **`1:6:12 / 1:8:16`**（呼应 **NVIDIA Rubin / AMD MI455X** 演进路线）。
3. **给芯片架构师的直接建议**：
   - 选配比前先定清**供电/散热余量 $\beta$**（常规 $\alpha \in [0.25, 0.40]$ 内 $\beta$ 为第一主导约束）与**产品战略定位**（均衡抗风险 vs 有底线一技之长）；
   - 紧功耗通用均衡首选 **`1:4:8`**，90% 保底差异化 FP4 专精首选 **`1:2:8`**，切忌放弃 FP8 或 FP4 走向极端偏科（`1:2:16` / `1:8:4`）。
