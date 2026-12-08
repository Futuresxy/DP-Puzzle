# `ratio_dse/results/` 实验结果与图表总目录

| 子目录 | 实验内容 | 核心查看入口 |
|---|---|---|
| `multi_model_figures/` | 5 大模型 DAC 2027 风格全套 4 图（矢量 PDF + 高清 PNG） | `fig1_hardware_budget.pdf`、`fig2_pareto_strategy.pdf`、`fig3_alpha_beta_minimax.pdf`、`fig4_scenario_heatmap.pdf` |
| `canonical_qwen3_32b/` | Qwen3-32B（64 层纯同构 Dense，统一 P0–P5，11 配比） | `summary.md`、`fixed_scores.csv`、`reference_bands.csv` |
| `canonical_qwen3_235b/` | Qwen3-235B-A22B（94 层纯同构 MoE，统一 P0–P5，11 配比） | `summary.md`、`fixed_scores.csv`、`reference_bands.csv` |
| `canonical_gpt_oss_120b/` | OpenAI `gpt-oss-120b`（原生 MXFP4+BF16，统一 P0–P5，11 配比） | `summary.md`、`fixed_scores.csv`、`reference_bands.csv` |
| `canonical_qwen4_35b/` | Qwen4-35B-A3B（30 DeltaNet + 10 QSA，统一 P0–P5，11 配比） | `summary.md`、`fixed_scores.csv`、`reference_bands.csv` |
| `canonical_deepseek_v41/` | DeepSeek-V4.1-Flash（11 行核心模板，统一 P0–P5，11 配比） | `summary.md`、`fixed_scores.csv`、`reference_bands.csv` |
| `dp11_kn_compare/` | K-扩展 vs N-扩展同台对照实验 | `summary.md`、`hardware.csv` |
