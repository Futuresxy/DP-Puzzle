# 背景与实现论据补充（2026-11-15）

## 编辑前审阅

本轮按作者要求修改中文 `main.tex` 的第二、三、四章。使用项目 academic-humanizer；作者明确授权调整背景次序和补充文献。摘要、引言、结论、英文稿、图源、测量数据及表格结构保留。作者同时编辑工作区，因此仅合入本轮相关段落。

| 位置 | 问题 | 修改依据与方案 |
| --- | --- | --- |
| II-A/B | 格式数值含义、GEMM 与点积阵列之间过渡不足 | 先说明元素指数/有效数与组 scale，再以逐元素 GEMM、DP 每拍长度、阵列峰值引出 H:Q:E |
| II 原 A | 把商业 MMA 的维度直接称为内部物理 DP 长度，且未给证据 | 删除未证实的 B200 内部 K 数字；采用本文已实现的 T8H16Q32E64 定义配比 |
| II-C | 资源共享分析偏目录式；原文把 Lutz Anchor 泛化为共同对齐基准 | 区分乘法分解、格式统一、融合归约、动态最大指数与固定 Anchor；按 Lutz Sec. II-A/B 修正 |
| II-C、III | C 接入与 scale 乘法的关系不足 | 解释前置/后置 C；后置是本文的组织选择，不把 FP4 描述为禁止前置 C |
| III | Group 与标准缩放块的粒度关系缺失；峰值公式和 label 重复 | 对照 `src/spec/dp/dptop/layout-and-scales.md` 补充广播与分组；峰值公式仅在 II 保留 |
| III、IV | 设计机制和 PPA 比较缺少相邻引用 | 分开写前人机制、本文实现及本文实测数据；保留数值、工艺代理说明和三个 insight |

## 一手资料与使用范围

- Rouhani 等，ISCA 2023，*With Shared Microexponents, A Little Shifting Goes a Long Way*，DOI [10.1145/3579371.3589351](https://doi.org/10.1145/3579371.3589351)；[作者预印本](https://arxiv.org/abs/2302.08007)：多级共享尺度、小移位与归约树的结合。其早期 MX 设计不直接等同 OCP MX v1.0。
- Rouhani 等，*Microscaling Data Formats for Deep Learning*，[arXiv:2310.10537](https://arxiv.org/abs/2310.10537)：元素格式与块尺度共同定义数值；与 OCP 规范分别承担研究背景和格式定义。
- Bertaccini 等，ARITH 2022，*MiniFloat-NN and ExSdotp*，DOI [10.1109/ARITH54963.2022.00010](https://doi.org/10.1109/ARITH54963.2022.00010)；[原文](https://arxiv.org/abs/2207.03192)：两项乘积与更宽累加输入融合，指数排序及共享规格化。
- Abdel-Aziz 等，MLSys 2021，[*Rethinking Floating Point Overheads for Mixed Precision DNN Accelerators*](https://proceedings.mlsys.org/paper_files/paper/2021/hash/e96c462898b47600c6f0b1c40979e8ca-Abstract.html)：整数/浮点共用低位宽内积基础、对齐与加法成本。引用正式会议版，不把其负载相关截断结论当作本文精度证明。
- Sun 等，TPDS 34(1), 246–261, 2023，DOI [10.1109/TPDS.2022.3217824](https://doi.org/10.1109/TPDS.2022.3217824)；[作者代码与书目](https://github.com/sunlex0717/DissectingTensorCores)：内部精度、运算顺序与舍入的数值行为。
- Tine 等，MICRO 2021，*Vortex*，DOI [10.1145/3466752.3480128](https://doi.org/10.1145/3466752.3480128)；[作者论文页面](https://blaisetine.github.io/publications/micro-21/)：开放 GPGPU 平台。点积阵列集成事实由 Ten-Four 支持，不归于原始 Vortex 论文。
- 已有书目 [MMA-Sim v3](https://arxiv.org/abs/2511.10909v3)：激活其关于累加顺序、截断、舍入和尺度位置的引用。
- 已有书目 [MFSA](https://arxiv.org/abs/2610.19645)：激活其脉动阵列内共享多格式 DPA、块边界重基准的相关工作；与本文空间分组归约区分。
- 已有 Lutz ARITH 2024 原文 Sec. II：late 方案按格式最大范围使用 68 位定点点积后接 FP32 加法器；early 方案以固定 Anchor 对齐乘积、以双向移位器对齐 C，并在共享压缩树融合。本文不沿用其位宽或宣称相同的正确舍入性质。
- `src/spec/dp/dptop/layout-and-scales.md`、`dp-top-v1.8.md`、`mixed-precision-expansion.md` 及对应 Verilog：本文 Group 的物理粒度、尺度复制、28/39 位窗口、22/31 位幅值和末级累加。

公开厂商规格沿用文中链接并复核。Zotero 本地 API 未运行，本轮使用本地论文 PDF 和一手公开资料；未更改 Zotero 配置或文库。

## 验证与交付

作者随后补充两项要求：调整已有面积/功耗图在第四章的位置；整理技术文档引用的显示格式。图源不变，允许调整 LaTeX 尺寸和浮动位置。

书目审阅发现：标准被标成 `Tech. Rep. Version 1.0`；正式论文仍显示预印本下载链接；技术文档 note 中含内部核查页码、源代码修订、访问日期及规格解释；期刊/会议名称写法不统一；Ventus 的 RISC-V/GPGPU 和 Vortex 的 3D 大小写未保护。将必要的技术文档规范为标准/手册/报告；核查细节移到 BibTeX 注释；使用 IEEEtran 原生 `CTLuse_url` 控制，正式出版物、标准和报告依靠完整出版信息定位，网页条目单独保留在线地址与访问日期。原始 URL 和 DOI 仍保存在 BibTeX，预印本保留 arXiv 标识及必要版本，不将其伪装成正式发表。

Q 格式的整数位计数约定已在文中自足定义，撤下仅用于该约定的 TI DSP 手册引用，保留书目记录。技术报告中去除的核查备注包括：DeepSeek-V4.1 的 Secs. 2.3/3.2 和源代码修订 314113f；Ascend 的 Table 3-1/PDF pp. 13–14；Rubin 的单 GPU 稠密训练取值口径（正文表注保留）；AMD 的旧访问记录。它们并非学术结论或实验数据。

最终检查：

- 正文引用由 22 项变为 29 项：新增六条学术文献，启用已有 MFSA/MMA-Sim，撤下仅用于记号约定的 TI 手册。保留作者新增的 Ventus 书目作为背景引用依赖，并保护 RISC-V/GPGPU 的大小写。
- `make -C paper pdf` 通过；无缺失引用、重复标签、BibTeX 警告或 overfull。修复了原有重复的阵列峰值公式标签。一次与编辑器自动编译并发的运行出现辅助文件写入冲突，最终稳定编译已通过。
- 对照编辑前快照，所有 `tabular` 数据一致；所有图源与 `paper/data` 文件 SHA-256 一致。图 5/6 共用一个跨栏浮动块并提前排入第四章，两张图各自保留图注和编号，不再在结论后形成独立图页。
- 目视检查：TABLE I 在第一页右栏顶部；基线面积图在第 6 页；九配比面积/功耗图在第 7 页，同行文分析相邻；第 9 页的 29 条参考文献按第 15 条分栏平衡。功耗图保持原始宽高比和图中文字，其较小标注来自原图；未擅自改图。
- 当前为 8 页正文 + 1 页参考文献。模板仍报告正文超过六页；此轮按作者要求完善背景与实现论据，尚未进行全篇篇幅压缩。
- 摘要、引言、结论和 `dp_puzzle.tex` 与本轮开始时一致。只暂存本轮第二至四章和参考文献分栏设置，作者其他未提交编辑保留在工作区。未运行新的硬件实验，未修改 RTL。
