# 微架构行文与相关工作修订（2026-11-15）

## 编辑前审计

作者明确要求学习 Ten-Four 的微架构叙述方式，而非逐段与之对照；摘要和核心比较采用 Ten-Four、TransDot、MXDOTP，移除 MPICC 的正文比较。按项目 academic-humanizer skill 先审计再改写；本轮结构与引用调整由作者明确授权。

| 位置 | 现状 | 修改方向与证据 |
| --- | --- | --- |
| 摘要、引言、结论 | Ten-Four 代理面效结果反复出现，压过自身贡献 | 摘要定位三项近邻工作；引言与结论围绕资源复用、配比组合和成本关系。代理比较集中在评估 |
| 背景 II-B | 单独讲 Ten-Four 流水、逐项寻找差异 | 扩展为算术库、融合点积与多格式共享的研究脉络；学习其“问题→构件→数据通路→实现”的描述顺序 |
| 架构 III | 开篇机制对照表和两处比较句打断设计说明 | 用自身数值结构解释 Lane、Group、DP 的划分、资源共享与接口；撤下机制对照表输入 |
| 相关工作 | 16 篇活跃引用，MPICC 仍作为直接对比 | 优先补回原书目中相关材料，并核验 Ten-Four 引用的基础研究；历史 BibTeX 条目不删除 |
| 评估 V-B | 只有 Ten-Four 定量表 | 纳入 TransDot、MXDOTP 已发表的数据，标明格式、工艺和实现阶段；未报告面积/单 DP 能效留空 |
| 已有结果 | 九配比 DC/SAIF 与固定面积结果有完整来源 | 保持原始数据、公式与倍率；不推导尚无同工况证据的全面胜出结论 |

## 本轮原始来源核验

- Ten-Four：作者提供的 `paper/references/tenfour.pdf`，v3，SHA-256 `01cac0924360ad176c0741d63d475e1bf020ea3e02c1fc22d64632473e776341`。写作参照为背景分类、逐构件解释及流水组织；原生数据仍取表 II。
- [HardFloat 官方文档](https://www.jhauser.us/arithmetic/HardFloat.html)：指数/有效数参数化、内部重编码、可分离舍入阶段。经作者后续要求，工具包资料不进入本轮活跃引用。
- [Sohn 与 Swartzlander，2016，IEEE 原文摘要](https://ieeexplore.ieee.org/abstract/document/7416176)：四项融合点积，共享指数比较、对齐和归约，TCAS-I 63(3), 370–378，DOI 10.1109/TCSI.2016.2525042。新增书目。
- [MiniFloat-NN / ExSdotp，作者存档](https://arxiv.org/abs/2207.03192) 及 [ETH 正式书目](https://www.research-collection.ethz.ch/entities/publication/e334b1e9-373a-4820-8625-259e226f1f91)：8/16 位输入、扩展精度点积、SIMD 封装，ARITH 2022 pp. 1–8，DOI 10.1109/ARITH54963.2022.00010。新增书目。
- [Cuyckens 等，作者全文](https://arxiv.org/html/2511.06313v1)：混合归约树与 SNAX 中的 8×8 MX 阵列；[官方会议日程](https://www.aspdac.com/aspdac2026/pdf/ASP-DAC_2026_Full_Program.pdf) 确认 ASP-DAC 2026 起页 611，arXiv 元数据给出 DOI 10.1109/ASP-DAC66049.2026.11420756。新增书目。
- [Burgess 等，IEEE 原文摘要](https://ieeexplore.ieee.org/abstract/document/8877390)：BF16 乘累加中数值语义与硬件成本的关系。补回既有引用并补 DOI。
- [Crafton 等，DAC 官方日程](https://www.dac.com/Portals/0/62DAC/Program/62DACProgram.pdf)：确认既有文献题目、作者与研究主题。IEEE 全文入口需要 JavaScript，本轮只引用题目所明确的低精度格式与 MAC 架构联合选择范围，不添加内部机制或数值结论。
- [MMA 数值模型，作者全文 v3](https://arxiv.org/html/2511.10909v3)：内部精度、归约次序、舍入共同影响 MMA 数值。补回既有引用；[作者出版列表](https://fanyangcs.github.io/projects/aihardware/) 确认 MICRO 2026，更新正式出处，保留原 citation key。
- [CUTLASS 4.8 官方文档](https://docs.nvidia.com/cutlass/4.8.0/media/docs/cpp/efficient_gemm.html)：分块 GEMM 与操作数复用。经作者后续要求，不使用工具文档扩充正文引用。
- [TransDot 作者全文](https://arxiv.org/html/2605.07245v1)：表 I 为 FP16/FP8 E4M3/FP4 E2M1 点积；表 II 为 12 nm、TT、0.8 V、1 GHz、布局布线后，能耗 1.80/0.84/0.41 pJ/FLOP。图 7 的 100×100 µm 是布局边界，不当作标准单元面积。原文未提供本表所需的绝对单元面积；原生块尺度不按普通 FP4 元素支持推定。
- [MXDOTP 作者全文](https://arxiv.org/html/2505.13159v1)：MXFP8 E4M3/E5M2，8 项点积，FP32 输出；比较取单元而非 Snitch 集群。其周围 FPU 支持更宽精度不等于 MXDOTP 自身执行 FP16。

保留的旧对比和过程归档继续可查。当前中文稿不接入 MPICC、LLMCompass 或完整推理 DSE。新增原文 PDF 不入版本控制。

## 作者后续要求与落实

- 引用优先正式论文。移除正文中的 `synopsysActivityPower` 和 `qwen3technicalreport` 引用，方法段仍如实保留工具与工作负载名称。没有引入与电路论文无关的模型报告；也不将报告改名为会议论文。
- FPnew 改为 IEEE TVLSI 29(4), 774–787, 2021；MXDOTP 改为 ASAP 2025, 81–84，[IEEE CS 会议目录](https://www.computer.org/csdl/proceedings/asap/2025/29kLjelIAFi) 与原文交叉核验；MMA 数值模型采用作者列出的 MICRO 2026 正式出处。各条目保留公开全文入口与既有 citation key。
- 新增 Zhang 等混合精度 FMA，TC 68(7), 1035–1048, 2019，DOI 10.1109/TC.2019.2895031。[作者发表列表](https://haozhang-qd.github.io/publications.html) 与 Ten-Four/TransDot 的书目一致；正文仅概述混合精度 FMA 主题，不引入未经全文核验的内部细节或数值。
- 新增 Raihan 等，ISPASS 2019, 79–92，DOI 10.1109/ISPASS.2019.00016；[作者发表列表](https://people.ece.ubc.ca/aamodt/publications.html) 与 [公开论文](https://arxiv.org/abs/1811.08309) 支持张量核架构建模背景。它属于相关工作，不是本文采用的建模框架。
- 按作者指定加入 baseline 功能面积拆解，复用 `H16Q32E64_area/area.csv` 的七类数据。新 PDF 为从原始数值绘制的矢量图，原 PNG 保留。逐类数据和归集含义见该目录 README。
- 评估顺序为基础实现比较、baseline 面积来源、专用化、九配比成本、固定面积取舍。所有配比维持 H16，避免将独立低精度 DP 当作保留完整精度能力的候选。
- 基础比较区分三个事实：Ten-Four 面效为工艺代理；TransDot 的 FP4 元素点积不是 MXFP4 块缩放；MXDOTP 专用 MXFP8 单元的面积效率高于本文多精度基线。表格列出真实结果，不将“基础设计先进”扩大成所有指标全面胜出。

## 完成核对

- 当前中文正文活跃引用由 16 项调整为 21 项：新增或补回 8 项学术工作，移除 MPICC、Qwen3 报告与 Synopsys 工具引用。书目新增 5 项，其余采用既有条目；旧条目未删除。
- 38 个唯一标签、10 处交叉引用、4 张图与全部 citation key 解析通过；架构 III 和组合 IV 以自身机制为中心，III 无逐项对标文字或机制对照表。
- 九配比证据 JSON、固定面积表、Ten-Four 原始代理结果与提交前逐字节一致。新三工作比较表由原文数据和保留 CSV 生成；TransDot 面积和 Ten-Four 单 DP 能效保持空缺。
- XeLaTeX/BibTeX 构建为 7 页，正文 6 页、参考文献 1 页，无缺失引用、未定义交叉引用或 overfull。参考文献一处 underfull 提示，已检查为可读的行间排版，不影响内容。
- baseline PDF 使用嵌入 STIXGeneral 字体且无栅格图层；已渲染检查七类占比、最小扇区标注、图例、表格及全部七页。
- 作者原有九配比图的 `0.8\columnwidth` 修改保留在工作区，本轮提交不纳入该独立改动。硬件/EDA 工作区文件及用户参考 PDF 不纳入本轮提交。
