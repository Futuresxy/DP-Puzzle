# `ratio_dse/` 多精度算力配比软硬件联合 DSE 工具

本目录仅保留最新、最精简的**通用三层建模框架**（已清理历史归档快照），支持外部用户直接填入自己的 **硬件 DP 成本表 + 自定义模型 JSON + 自定义 Prefill Trace**，一键输出**均衡抗风险（Minimax Regret）**与**带底线一技之长（90%/80% Floor Specialist）**的算力配比选型报告。

---

## 目录结构

```text
ratio_dse/
├── area_model/                  # 【1. 硬件成本与算力模型】
│   ├── chip.py                  # 等面积物理核数、等功耗暗硅限核与有效 TFLOPS
│   ├── build_dp11_inputs.py     # 从 hw/lab 生成 11 配比 K/N 扩展表
│   └── hardware/                # 硬件单 DP 成本 CSV（dp11_k_ext.csv, dp11_kn_ext.csv）
├── compute_model/               # 【2. 大模型多精度 GEMM 计算量模型】
│   ├── generic_model.py         # 同构 Transformer 与声明式核心 GEMM 模板解析器
│   └── workload.py              # Prefill Trace 加权与标准化单调精度迁移
├── workloads/                   # 【3. 模型配置、统一迁移协议与 Trace】
│   ├── models/                  # 模型 JSON（5 个内置代表模型，用户在此新增自定义模型）
│   ├── migrations/              # 全模型通用 6 档迁移协议（migrations_canonical.json）
│   └── traces/                  # Prefill 请求上下文长度分布 CSV
├── configs/                     # 【4. 实验配置文件（把硬件+模型+Trace+预算串起来）】
│   └── canonical_*.json
├── dse/                         # 【5. 联合评估、预算扫描与绘图引擎】
│   ├── run.py                   # 主运行入口
│   ├── budgets.py               # 二维 (α, β) 精确预算扫描
│   ├── evaluate.py              # 无偏评价（GM / Minimax Regret / 90% & 80% 保底专精）
│   └── plot_multi_model.py      # DAC 2027 风格 4 图一键生成
├── results/                     # 【6. 统一实验报告与图表输出】
├── doc/                         # 【7. 方法论与设计规范】
└── tests/                       # 【8. 单元测试】
```

---

## 新用户 4 步端到端实操指南

### 第 1 步：准备硬件 DP 成本表（放入 `area_model/hardware/my_dp.csv`）

每行填写一种候选配比（需包含基线如 `1:2:4`），`idle_mw` 可省略（默认 `0` 对应核级断电门控）：

```csv
ratio,ext_type,top,area_um2,h_native,q_native,e_native,bf16_total_mw,mxfp8_e4m3_total_mw,mxfp4_e2m1_total_mw,idle_mw,frequency_hz,ii_cycles
1:2:4,baseline,dp_top,13843.46,16,32,64,12.62,13.93,10.28,0.12,1000000000,1
1:4:8,k_ext,dp_top_q64e128,23209.02,16,64,128,12.91,25.39,18.36,0.18,1000000000,1
```

### 第 2 步：添加模型 JSON（`workloads/models/my_model.json`）与 Trace（`workloads/traces/my_trace.csv`）

- **方式 A（传统同构 Dense/MoE 模型）**：填 `"arch": "transformer"`，系统自动展开全网并打标准角色标签（参考 `workloads/models/qwen3_32b.json`）。
- **方式 B（复杂异构模型，只写核心 GEMM）**：填 `"arch": "gemm_template"`，给每个核心算子标明 `role`（5 类之一：`ffn_routed` / `ffn_shared` / `attn_proj` / `attn_core` / `head_ctrl`）、原生 `precision`、`layers` 与 `formula`（`dense` / `fixed_dense` / `causal_attn` / `swa_attn` / `sparse_attn`）：

```json
{
  "arch": "gemm_template",
  "name": "My-Custom-LLM",
  "max_context": 1048576,
  "operators": [
    {"name": "moe_ffn",   "role": "ffn_routed", "precision": "BF16", "layers": 32, "formula": "dense",       "token_mult": 4, "n": 2048, "k": 4096, "repeat": 3},
    {"name": "qkv_o",     "role": "attn_proj",  "precision": "BF16", "layers": 32, "formula": "dense",       "n": 4096, "k": 4096, "repeat": 4},
    {"name": "main_attn", "role": "attn_core",  "precision": "BF16", "layers": 32, "formula": "sparse_attn", "heads": 32, "head_dim": 128, "topk": 2048},
    {"name": "lm_head",   "role": "head_ctrl",  "precision": "BF16", "layers": 1,  "formula": "fixed_dense", "m": 1, "n": 151936, "k": 4096}
  ]
}
```

- **自定义 Prefill Trace**（`workloads/traces/my_trace.csv`，仅 2 列）：
```csv
input_tokens,requests
2048,120
16384,450
65536,180
```

### 第 3 步：新建实验配置（`configs/my_study.json`）

```json
{
  "hardware": "../area_model/hardware/my_dp.csv",
  "model": "../workloads/models/my_model.json",
  "migrations": "../workloads/migrations/migrations_canonical.json",
  "trace": "../workloads/traces/my_trace.csv",
  "contexts": [1024, 2048, 4096, 8192, 16384, 32768, 65536, 131072, 262144, 524288, 1048576],
  "scenarios": ["P0", "P1", "P2", "P3", "P4", "P5"],
  "baseline": "1:2:4",
  "baseline_cores": 36,
  "core": {"arrays_per_core": 4, "array_m": 8, "array_n": 8},
  "alpha": "0.327",
  "beta": "1",
  "fixed_lengths": "upper_edge",
  "sweep_lengths": "upper_edge",
  "sweep": {"alpha": ["0.25", "0.50", "0.01"], "beta": ["1", "2", "0.1"]}
}
```

### 第 4 步：一键运行 DSE 并读取选型结论

```bash
cd ratio_dse

# 运行全周期 P0-P5 多场景联合评估
python3 dse/run.py --config configs/my_study.json --output results/my_exp

# 或仅运行近期现实演进 P0-P4（排除远期全 FP4 注意力）
python3 dse/run.py --config configs/my_study.json --scenarios P0 P1 P2 P3 P4 --output results/my_exp_p4

# 或仅运行单一指定场景（如 P3）
python3 dse/run.py --config configs/my_study.json --scenarios P3 --output results/my_exp_p3

# 直接查看自动生成的选型报告（含三精度有效算力、GM、Max Regret、90%/80% 底线一技之长推荐）
cat results/my_exp/summary.md

# 运行单元测试
python3 -m unittest discover -s tests -v
```
