# 微架构论文重构与证据记录（2026-11-15）

分支：`paper/dp-microarchitecture`。作者授权将论文主线调整为多精度资源复用、专用 Group 组合增配、综合面积与活动功耗，以及固定面积下的分精度峰值算力。中文入口为 `paper/main.tex`；英文稿保留上一轮内容，待中文审阅后同步。

## 改写前审阅

| 位置 | 问题 | 本轮处理 |
| --- | --- | --- |
| 摘要、引言、结论 | 主要贡献与结论仍围绕 DeepSeek 负载和联合 DSE | 改为共享架构、配比实现机制、成本与收益三项贡献 |
| 第 II 章 | 架构相关工作仅作概括，系统建模占据定位段落 | 依据原文补充 SIMD FMA、融合点积、位级复用、缩放点积及阵列组织 |
| 第 III 章 | 共享基础与专用扩展挤在同一章，接口为何支持组合不突出 | 分为多精度资源复用和专用通路组合两章，围绕统一部分和接口解释复用边界 |
| 第 IV/V 章 | 混有带宽模型、负载提取、精度迁移和联合搜索 | 当前正文集中到九配比硬件表征和面积约束下的峰值分析；历史模型与结果保留在原目录和 Git 历史 |
| 相关工作比较 | 可配置性容易被过度概括为本文独有 | 明确 Ten-Four 的格式裁剪/点积长度配置、TransDot 的算术复用；本文突出保持基础能力的定向容量增配 |
| 图与数值 | 解包图的数量标签已有待修正记录；旧九配比表尚有待补单元格 | 正文采用作者已有总架构图和完整九配比成本图；新表直接读取最终 27 点 CSV |

## 原文核验与引用用途

全部引用键来自 `references/references.bib`，未新增书目条目。

| 引用键 | 核验原文 | 本文使用的内容 |
| --- | --- | --- |
| `ocpmx2023` | [OCP MX v1.0 §§5–6](https://www.opencompute.org/documents/ocp-microscaling-formats-mx-v1-0-spec-final-pdf) | E8M0、32 元素块、组缩放点积及实现定义的内部精度 |
| `nvidia2024nvfp4` | [NVIDIA 原始说明](https://developer.nvidia.com/blog/introducing-nvfp4-for-efficient-and-accurate-low-precision-inference/) | 16 元素 E4M3 块尺度及算子外层的 FP32 张量尺度 |
| `hifloat4` | [HiFloat4 v2 §II](https://arxiv.org/html/2602.11287v2) | 64 元素 E6M2 尺度及 8/4 元素微指数 |
| `nvidiahgx` | [HGX 规格和脚注](https://www.nvidia.com/en-us/data-center/hgx/) | B200/B300 的稠密 16:8:4 位峰值配比为 1:2:4 和 1:2:6 |
| `lutzFusedFP84Way2024` | [ARITH 2024 作者论文](https://www.ac.uma.es/arith2024/papers/Fused%20FP8%204-Way%20Dot%20Product%20with%20Scaling%20and%20FP32%20Accumulation.pdf) | 早/晚累加、定点 Anchor、四项 FP8 乘积和 FP32 输出 |
| `mach2020fpnew` | [FPnew v1 §II](https://arxiv.org/html/2007.01530v1) | 并行/合并 format slices、SIMD FMA 和可配置格式/流水 |
| `bitfusion2018` | [Bit Fusion v2 §§II–III](https://arxiv.org/html/1712.01507v2) | 低位宽整数 BitBrick 的动态组合与分解 |
| `rout2026tenfourv3` | [Ten-Four v3 §§II–IV](https://arxiv.org/html/2512.00053v3) | 统一浮点/整数点积、MX、活动通道门控；明确承认设计时格式裁剪与长度配置 |
| `transdot2026` | [TransDot v1 §II, Tables I–II](https://arxiv.org/html/2605.07245v1) | 多模式乘法/移位复用、FP16/8/4 的 2/4/8 项点积及 FP32 累加 |
| `islamoglu2025mxdotp` | [MXDOTP v1 §III, Table III](https://arxiv.org/html/2505.13159v1) | E5M3 内部表示、八项 MXFP8 点积、早累加与 Snitch SSR 尺度供数 |
| `huangMPICCMultiplePrecisionInterCombined2025` | [作者 ASP-DAC 报告 pp. 11–14, 21–25](https://www.aspdac.com/aspdac2025/archive/pdf/4A-4.pdf) | 异构低精度操作数、Variable-SR 和多步高精度仿真 |
| `mfsa2026` | [MFSA v1 §II](https://arxiv.org/html/2610.19645v1) | 多格式脉动阵列与跨 MX 块的在线累加尺度重定基 |
| `zhao2026mxlike` | [MX-Like v1 §III](https://arxiv.org/html/2610.26083v1) | 尺度及 A/B 元素格式联合探索、专用 datapath 模板和 NPU 集成 |

## 实现与结果依据

- 架构：`src/spec/dp/dptop/dp-top-v1.8.md`、`mixed-precision-expansion.md`、`low-precision-tops.md`。统一接口承载 31 位幅值、符号、Anchor、比较指数及状态；E 专用组移除逐元素宽对齐，Q/QE 保留所需对齐；扩展规约采用 carry-save 双行与唯一 CPA。
- 测量：`hw/data/dp_latest_area_power_20261112.csv`。选取保留 T8/H16/INT8 的九种配置及 BF16/MXFP8 E4M3/MXFP4 E2M1 共 27 点，固定 N12 TT/0.7 V/85°C/1 GHz、L8/II=1、ICG。正文简述 DC、门级 SAIF 和 Power Compiler 方法；版本、run ID、校验和仍在证据文件。
- 两个独立低精度设计 E64、Q32E64 只用于说明功能专用化的面积/功耗变化，未把它们与保留全部格式的九配比混为同等能力。
- 面积预算沿用现有公式和场景：每核 256 个 DP、基准 36 核、基准计算面积占比 0.30、固定外围面积。新生成九种部署和各模式峰值；这些是解析结果，不含模型推理时延或整芯片功耗。
- E256 和 Q128E256 的综合包含组合层级展开，面积/功耗为满足同频约束后的完整实现成本。未进行新的 RTL、综合或功耗实验。

## 写作与交付范围

使用 `.skill/academic-humanizer/SKILL.md` 做证据与措辞审阅；此次结构调整依作者明确授权执行。保持技术限定集中在定义和实验方法：模式互斥、FP32 输出前的有限窗口截断、综合后功耗边界和面积模型假设。正文不使用待完成声明、实现日志和以否定句反复自辩的段落。

原有 `paper/sections/04_evaluation.tex` 的作者未提交图宽修改（`0.8\columnwidth`）继续保留。作者架构图不重画；本轮不生成新的架构示意图。论文要求核对 [DAC 2027 Research Track](https://dac.com/2027/program/research-manuscript-submissions)，正文目标为 6 页，另 1 页参考文献。

## 完成后的复核

- `scripts/analyze_dp_ratios.py` 直接读取最终 CSV，核验 27 点的工况、时序参数、状态和单位 MAC 能耗；生成九配比指标、来源指纹和固定面积表。该脚本是既有电路数据的派生分析，不调用 EDA。
- `$1:2:16$`：面积倍率 1.836844、E 功耗倍率 2.624190、E 单位 MAC 能耗倍率 0.656047。固定面积下部署 28 核，E 总峰值倍率 3.111111。
- `$1:8:16$`：面积倍率 2.902889，部署 22 核，Q/E 总峰值倍率均为 2.444444。相对 `$1:2:16$`，面积增加 58.04%，E 功耗增加 32.41%。
- 按作者后续要求，相关比较聚焦其提供的 Ten-Four v3，使用机制对照及基础面效表。沿用此前工艺代理口径，原文全格式/专用配置共同列示；直接复现要求与数值依据见 `tenfour_baseline_20261115.md`。旧多工作 PPA 表保留但不再引用。
- 递归检查中文入口及其 11 个 LaTeX 输入：六章、16 个引用键、36 个标签；所有引用键存在、交叉引用可解析、图源齐备。源稿无联合 DSE、DeepSeek 收益或待完成实验声明。
- 使用 XeLaTeX/BibTeX 独立输出目录 `build/microarchitecture/` 完成编译，正文 6 页、参考文献 1 页；最终日志无未解析引用、LaTeX 警告或 overfull。已查看最终 PDF 中的架构、成本、相关工作和固定面积表的实际排版。
- 完整审阅 PDF：`paper/build/microarchitecture/main.pdf`。独立目录避免与编辑器自动构建同时写入 `build/main.xdv`；常用入口仍为 `make -C paper pdf`。
