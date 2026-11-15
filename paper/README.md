# DAC 2027 论文

中文论文统一在 [main.tex](main.tex) 中编辑。摘要、五章正文、全部在用表格、图注和 AI 使用说明均已内联，按中文注释分段；不再维护独立 `sections/` 或 `tables/`。合并使用工作区当前内容，保留作者的摘要修改，没有改写正文。

## 章节位置

在编辑器中搜索以下注释即可定位。

| 内容 | 注释 | 中英对应标识 |
| --- | --- | --- |
| 摘要与关键词 | `摘要与关键词` | `00_abstract.tex` |
| I 引言 | `第一章：引言` | `01_introduction.tex` |
| II 背景与相关工作 | `第二章：背景与相关工作` | `02_background.tex` |
| III 点积微架构 | `第三章：面向配比探索的组合式点积微架构` | `03_architecture.tex` |
| IV 硬件评估 | `第四章：硬件评估与配比分析` | `04_evaluation.tex` |
| V 结论 | `第五章：结论` | `06_conclusion.tex` |

`BEGIN/END REVIEW PAIR` 是与英文稿对应的注释标记，其中 `.tex` 名称只是稳定标识，不是外部文件路径。保留标记，直接修改其中的文字和表格即可。表格由 `BEGIN/END INLINE TABLE` 标出。

## 编译与预览

```bash
make -C paper pdf       # 编译中文，输出 paper/build/main.pdf
make -C paper watch     # 保存后持续编译，Ctrl-C 退出
make -C paper clean     # 清理当前辅助产物
```

采用 XeLaTeX、IEEEtran 10 pt 双栏模板，配置位于 `.latexmkrc`。VS Code 可打开 `paper/paper.code-workspace`，编辑 `main.tex`，用 LaTeX Workshop 预览 `build/main.pdf`。SyncTeX 支持源码与 PDF 双向定位。

[当前中文 PDF](build/main.pdf) 是唯一现行中文预览。旧 `chapter-review`、`microarchitecture` 及其他编译历史目录已清理。当前为 7 页正文加 1 页参考文献，最终投稿前仍需压缩正文。TABLE I 位于第一页右栏顶部；九配比面积图和功耗图共用跨栏浮动块，位于第四章分析区域。

## 逐章修改与英文同步

作者逐章修改中文，再同步到英文单文件 [dp_puzzle.tex](dp_puzzle.tex)。当前已按作者要求补充中文第二至四章的相关工作与实现论据：背景按数值格式、点积阵列、通路复用和工业配比组织；第三章补充尺度块与物理 Group 的映射；第四章保留原始实验数值并补充比较依据。

2026-11-16 已将作者当前中文第一、二章逐段同步到英文，保留章节组织、公式、引用和表格数据，并采用一句一行的正文源码。使用 `.skill/deepseek_translate` 与 `chinese-academic-translation` 技能，并按 `academic-humanizer` 复核。两章的中英结构核对、语言检查及编译通过；[英文 PDF](build/dp_puzzle.pdf) 中 TABLE I 位于第一页右栏。为避免重复标签，第三章原峰值公式改为引用第二章的同一公式，其余内容未重译。英文摘要、第三章及后续内容仍有历史 DSE 叙述，待对应章节同步；当前整稿为 7 页正文加 1 页参考文献，尚非最终投稿稿。详见[翻译审阅记录](references/notes/translation_i_ii_20261116.md)。

同日按作者反馈，中文第四章末尾已恢复固定面积下的核心部署与芯片峰值分析，英文对应小节同步更新。30% 标定基线 DP 计算面积占比，候选保持每核外围面积不变；九配比表同时列出整核面积、整数核心数和 BF16/MXFP8/MXFP4 峰值。中文仍由第四章直接进入结论；英文其余历史 DSE 内容待逐章同步。[恢复说明](references/notes/fixed_area_restore_20261116.md) · [解析数据与复算](data/fixed_area/README.md)。

随后按作者要求凝练中文第四章，以结论前置组织 dimK、面积构成、相关比较、八种增配成本和芯片级配比前沿。第四章中文字符数减少约 46%；比较表的 DP-Puzzle 列补入 Q32E64，明确 QE 扩展中的 FP8 最高模式功耗。固定面积分析以 Ascend 950DT 的公开 36 核规格为规模参考，补充 H/Q/E 与 Q/E 两种目标的 Pareto 集合；模型面积参数仍为本文设定。仅缩小基线面积图与九配比面积图的 LaTeX 显示宽度，功耗图保留跨栏全宽。该轮第四章中文修订待作者审阅后再同步英文，英文源码未改。[本轮记录](references/notes/evaluation_condensed_20261116.md)。

修改一章时，在 `main.tex` 与 `dp_puzzle.tex` 中定位同名 `REVIEW PAIR` 标记。完成该章翻译后可执行：

```bash
make -C paper -f Makefile.en check PYTHON=python3.11 SECTION=02_background
python3.11 paper/scripts/check_bilingual.py --section 01_introduction --section 02_background
make -C paper -f Makefile.en pdf
# 全部章节同步后再执行全稿核对：
make -C paper -f Makefile.en check PYTHON=python3.11
```

核对覆盖章节结构、引用、公式、表格数值和图源，不自动翻译或覆盖任何稿件。未同步章节报告差异属于当前状态。

## 图片、书目与数据

- `figures/`：保留作者已有图片。所有绘图由作者控制，不自动新画、重绘或转换；图注在 `main.tex` 编辑。
- `references/references.bib`：统一书目，保留外部 BibTeX 资源。
- 参考文献使用原版 IEEEtran，保留标准作者缩写及会议/期刊简称。正式论文显示卷期、页码和 DOI；IEEEtran 1.14 不直接读取 `doi`，因此 `note` 同步输出可点击 DOI，原字段继续保留。作者稿链接保存在 `archiveurl`。规范、手册、报告和网页通过 `url` 原生显示在线地址，`CTLuse_url=yes`；预印本保留年份、arXiv 编号和链接，不补造卷期。中文末页使用 `\IEEEtriggeratref{15}` 平衡双栏，增删引用后检查其位置。不得为了压缩篇幅隐藏必要的出版信息。
- `data/dimk/`：四档原生点积长度的原始面积、十二个功耗点及复算脚本。
- `data/DP_area_power/dp_latest_area_power_20261112.csv`：九配比分析采用其中 H16 的 27 个功耗点。
- `data/fixed_area/`：九配比固定面积部署的 JSON/CSV 和只复算、不绘图的入口；`analyze.py --check` 核对中英主稿的内联数值表。
- `data/process_normalization/`：比较表的原始输入、工艺代理结果及归一化脚本。显式运行 `normalize_table.py` 只更新 `main.tex` 中两处生成数值块，不生成独立表格文件。
- `template/`：LaTeX 模板及来源；`submission/`：投稿要求和 AI 使用记录。

历史实验数据与脚本保留。旧表格源码可从 Git 历史查阅；历史实验脚本显式运行时将临时 LaTeX 表写入 `build/legacy-tables/`，不作为独立论文源文件维护。普通编译不会运行实验或绘图。

[逐章审阅记录](references/notes/chapter_review_20261115.md) · [单文件迁移记录](references/notes/single_source_20261115.md) · [比较数据来源](references/notes/dp_comparison.md)

[背景与实现论据补充、书目整理](references/notes/background_evidence_20261115.md)

[IEEE 引用完整性复核与修正](references/notes/ieee_references_audit_20261115.md)（更新上一轮的书目显示策略）
