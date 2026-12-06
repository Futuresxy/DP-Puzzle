# DP-Puzzle 芯片算力配比 DSE 建模规格书（DSE Modeling Spec）

> **定位**：面向多精度 AI 芯片（BF16 / MXFP8 / MXFP4）的开放式算力配比设计空间探索（DSE）建模工具。  
> **核心理念**：将 **实测单 DP 硬件 PPA**、**芯片级面积与功耗双约束**、**模型算子级 FLOPs 拆解** 与 **真实上下文请求分布（Trace）** 耦合在同一套确定性解析模型中，定量输出不同算力配比与扩展路线（K-扩展 vs N-扩展）下的有效算力与端到端 GEMM 加速比。

---

## 1. 端到端建模架构与数据流

```mermaid
flowchart LR
    subgraph Inputs["输入层 (Inputs)"]
        H["单 DP 实测 PPA 表<br/>(dp9_area_power.csv /<br/>dp_kn_compare.csv)"]
        C["芯片与预算配置<br/>(study.json: core, N0, α, β)"]
        M["模型结构配置<br/>(DeepSeek-V4.1 /<br/>通用 Transformer-MoE /<br/>operator_ledger CSV)"]
        P["精度迁移策略<br/>(migrations.json)"]
        T["真实请求长度分布<br/>(agent_first_histogram.csv)"]
    end

    subgraph Engine["核心建模层 (ratio_dse/dse/)"]
        CHIP["chip.py<br/>等面积物理核数 N_phys<br/>等功耗开启核数 N_act<br/>三精度有效吞吐 R_j,p"]
        WORK["workload.py<br/>deepseek_v41.py / generic_model.py<br/>逐层算子拆解 → 精度映射 →<br/>Trace 频率加权 FLOPs"]
        SWEEP["budgets.py<br/>精确事件切分<br/>(α, β) 二维预算空间扫描"]
    end

    subgraph Outputs["输出层 (Results)"]
        SUM["summary.md<br/>绝对算力与排名总览"]
        CSV["hardware.csv / fixed_scores.csv /<br/>reference_bands.csv / ..."]
        FIG["five_scenarios_compare.pdf<br/>budget_sweep.pdf"]
    end

    H --> CHIP
    C --> CHIP
    M --> WORK
    P --> WORK
    T --> WORK
    CHIP --> SWEEP
    WORK --> SWEEP
    CHIP --> SUM
    WORK --> SUM
    CHIP --> CSV
    WORK --> CSV
    SWEEP --> CSV
    CSV --> FIG
```

---

## 2. 硬件与预算约束建模（`chip.py`）

### 2.1 Core 与基础阵列几何参数

支持两种等价配置方式（`resolve_dp_per_core`）：
- **显式阵列几何**（推荐用于架构探索）：
  ```json
  "core": {
    "arrays_per_core": 4,
    "array_m": 8,
    "array_n": 8
  }
  ```
  自动推导每核 DP 总数 $D = N_{\text{arrays}} \times M_{\text{array}} \times N_{\text{array}}$（默认 $4 \times 8 \times 8 = 256$）。
- **标量兼容模式**：直接配置 `"dp_per_core": 256`。

### 2.2 等面积约束 $\rightarrow$ 物理核数 $N_{\text{phys}}$

设基线配比（如 `1:2:4`）拥有 $N_0$ 个计算核（默认 $N_0 = 36$），基线单 DP 面积为 $A_{\text{base}}$，且 DP 阵列占单核总面积的比例为 $\alpha \in (0, 1]$。  
假设更换候选 DP $j$（单 DP 面积 $A_j$）时，**单核非阵列外围面积（SRAM、控制、互连等）保持不变**，记单 DP 面积比 $r_j = A_j / A_{\text{base}}$，则候选单核面积相对于基线单核的倍率为：
$$1 - \alpha + \alpha r_j = 1 + \alpha (r_j - 1)$$

在芯片总计算面积预算 $A_{\text{chip}} = \frac{N_0 \cdot D \cdot A_{\text{base}}}{\alpha}$ 恒定的条件下，候选设计 $j$ 可部署的最大整数物理核数为：
$$N_{\text{phys},j}(\alpha) = \left\lfloor \frac{N_0}{1 + \alpha (r_j - 1)} \right\rfloor$$

### 2.3 等功耗约束 $\rightarrow$ 精度相关开启核数 $N_{\text{act}}$

以基线全核运行**最高功耗精度模式**时的阵列总功耗作为参考基准（$\beta = 1$）：
$$P_{\text{ref}} = N_0 \cdot D \cdot \max_{p \in \{\text{BF16, MXFP8, MXFP4}\}} P_{\text{on},\text{base},p}$$

给定阵列功耗预算倍率 $\beta > 0$，总阵列功耗上限为 $P_{\text{budget}}(\beta) = \beta \cdot P_{\text{ref}}$。  
当芯片运行精度模式 $p$ 时，开启 $k$ 个核、其余 $N_{\text{phys},j} - k$ 个核处于空闲状态（仍消耗静态/空闲功耗 $P_{\text{idle},j}$），总阵列功耗为：
$$P_{\text{array}}(j, p, k) = D \cdot \left( N_{\text{phys},j} P_{\text{idle},j} + k (P_{\text{on},j,p} - P_{\text{idle},j}) \right)$$

因此，在不超过 $P_{\text{budget}}(\beta)$ 且不超过物理核数 $N_{\text{phys},j}$ 的前提下，精度 $p$ 最多可同时开启的整核数为：
$$N_{\text{act},j,p}(\alpha, \beta) = \max\!\left(0,\ \min\!\left(N_{\text{phys},j},\ \left\lfloor \frac{P_{\text{budget}}(\beta)/D - N_{\text{phys},j} P_{\text{idle},j}}{P_{\text{on},j,p} - P_{\text{idle},j}} \right\rfloor\right)\right)$$

> **物理含义**：当候选配比的单 DP 功耗显著高于基线时，$N_{\text{act},j,p} < N_{\text{phys},j}$，即出现 **功耗墙导致的暗硅（Dark Silicon）**。

### 2.4 有效芯片算力（绝对吞吐）

对精度模式 $p$，候选设计 $j$ 的单核峰值吞吐与整芯片有效吞吐（按 $2\ \text{FLOP/MAC}$）为：
$$R_{j,p}(\alpha, \beta) = N_{\text{act},j,p}(\alpha, \beta) \cdot D \cdot K_{\text{native},j,p} \cdot \frac{2 f_j}{\text{II}_j} \cdot \eta_{j,p}$$
其中 $f_j$ 为工作频率（Hz），$\text{II}_j$ 为发射间隔（cycles），$\eta_{j,p} \in (0, 1]$ 为可选的有效利用率系数（CSV 中 `eff_bf16 / eff_mxfp8 / eff_mxfp4`，默认 `1.0`）。

---

## 3. K-扩展 vs N-扩展设计实现建模

本工具通过 `build_dp11_inputs.py` 直接从最新 1 GHz 14 点实测表 [hw/lab/dp_ratios_1ghz/2026-12-04-v1/data.csv](file:///home/songxy/workspace/DP-Puzzel/hw/lab/dp_ratios_1ghz/2026-12-04-v1/data.csv) 生成两份标准硬件输入：
- [inputs/dp11_k_ext.csv](file:///home/songxy/workspace/DP-Puzzel/ratio_dse/dse/inputs/dp11_k_ext.csv)：11 种全精度 K-扩展配比（`1:2:4`、`1:2:6/8/12/16`、`1:4/6/8:4`、`1:4:8`、`1:6:12`、`1:8:16`）。
- [inputs/dp11_kn_ext.csv](file:///home/songxy/workspace/DP-Puzzel/ratio_dse/dse/inputs/dp11_kn_ext.csv)：上述 11 种 K-扩展 + 由独立低精度单元（`e64`、`q32`、`q32e64`）与 `dp_top` 并联组成的 9 种 N-扩展对照组（共 20 个候选）。

## 3a. 多口径评价模块（`evaluate.py`）

为避免单一主观权重左右结论，`evaluate.py` 对每个候选配比统一输出 4 类互补指标：
1. **硬件纯算力倍率**：相对基线 `1:2:4` 的 `BF16 / MXFP8 / MXFP4` 有效 TFLOPS 倍率。
2. **时间加权 `All` 与几何平均 `Geomean`**：分别衡量总机时吞吐与各场景等权相对加速。
3. **最小最大遗憾值 `Max Regret`**：$\max_s (1 - \text{Speedup}_j(s)/\max_k \text{Speedup}_k(s))$，用于识别跨未来演进最稳健、不踩大坑的配比。
4. **带底线红线的专精峰值（Constrained Peak）**：在满足所有场景不低于基线 $\tau$（默认展示 `90%` 与 `80%` 两档）的前提下，找出目标场景峰值增益最高的配比。

---

## 4. 工作负载、精度迁移与 Trace 加权（`workload.py`）

### 4.1 三种模型输入路径

1. **DeepSeek-V4.1-Flash 专用拆解**（[deepseek_v41.py](file:///home/songxy/workspace/DP-Puzzel/ratio_dse/dse/deepseek_v41.py)）：完整建模 40 层 Encoder/Decoder、SWA/CSA2 注意力、MoE 与 Indexer。
2. **通用 Transformer / MoE 生成器**（[generic_model.py](file:///home/songxy/workspace/DP-Puzzel/ratio_dse/dse/generic_model.py)）：在模型 JSON 中声明 `"arch": "transformer"`，只需填写层数、隐藏维、GQA 头数、FFN/MoE 维度与默认精度（示例见 [inputs/example_llama3_70b.json](file:///home/songxy/workspace/DP-Puzzel/ratio_dse/dse/inputs/example_llama3_70b.json)），即可自动生成逐层 prefill 算子账本。
3. **外部算子账本导入**（`operator_ledger` CSV）：用户可直接提供任意模型/框架导出的 `(context, segment, layer_id, kernel, precision, flops)` 明细。

### 4.2 精度迁移与时间计算

- **场景迁移（`migrations.json`）**：按算子组将原生精度映射为目标计算精度（`BF16` / `FP8` / `FP4`），支持多场景继承。
- **单请求理想计算时间**：对上下文长度 $L$ 和场景 $s$，汇总三种精度的总工作量 $W_{s,L,p}$（FLOPs），则设计 $j$ 的理想计算时间为：
  $$T_j(s, L) = \sum_{p \in \{\text{BF16, MXFP8, MXFP4}\}} \frac{W_{s,L,p}}{R_{j,p}}$$
- **Trace 频率加权与综合加速比**：按请求直方图权重 $w_L$ 加权得到场景期望时间 $\bar{T}_j(s) = \sum_L w_L T_j(s, L)$，再按场景权重 $\gamma_s$（默认等权）汇总得到总期望时间 $\bar{T}_j(\text{All}) = \sum_s \gamma_s \bar{T}_j(s)$。相对基线的加速比为：
  $$\text{Speedup}_j(s) = \frac{\bar{T}_{\text{base}}(s)}{\bar{T}_j(s)}$$

---

## 5. 精确预算空间扫描（`budgets.py`）

在 $(\alpha, \beta)$ 二维平面上，所有候选设计的物理核数 $N_{\text{phys},j}(\alpha)$ 和开启核数 $N_{\text{act},j,p}(\alpha, \beta)$ 都是分段常值函数。  
`budgets.py` **不采用粗粒度网格采样**，而是解析求解所有导致核数跳变的精确临界点（`area_events` 与 `power_intervals`），将预算域精确划分为若干常值子矩形，在每个子矩形内精确比较各候选设计的平均时间，从而无误差地统计每个显示格内的优势配比覆盖份额与平均加速比。

---

## 6. 快速使用指南

```bash
cd ratio_dse/dse

# 1. 运行默认 DeepSeek-V4.1 五场景实验（自动生成 summary.md 与全部 CSV）
python3 run.py --config study.json --output results --no-plots
python3 verify.py results

# 2. 运行 K-扩展 vs N-扩展同台对比实验
python3 run.py --config study.json --hardware inputs/dp_kn_compare.csv --output results-kn --no-plots

# 3. 查看自动生成的结论报告
cat results-kn/summary.md
```

---

## 7. 模型边界与假设说明

为保证分析结论透明可追溯，当前解析模型明确以下边界：
- **包含**：单 DP 实测面积与三精度动态/静态功耗、核级面积与功耗约束、暗硅限核、算子级 GEMM/Attention FLOPs、真实上下文长度分布。
- **不包含（留作后续扩展）**：片外 HBM 带宽瓶颈（Decode 阶段 Memory-bound）、片上访存/格式转换开销、非 GEMM 算子（LayerNorm/Softmax/FP32 归约）耗时。
