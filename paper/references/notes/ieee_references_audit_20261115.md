# IEEE 参考文献完整性复核（2026-11-15）

## 原因与修正范围

作者指出上一轮条目过短，要求按标准学术引用恢复完整信息。本轮只调整书目和参考文献排版，不改正文、引用键、编号顺序、图表或实验数据。

1. 上轮将 `DPBSTcontrol.CTLuse_url` 设为 `no`，隐藏了标准、产品手册、白皮书和报告的在线来源，仅三条网页通过 note 手工显示 URL。恢复原生 URL 输出，撤掉 note 中手写的重复 `[Online]. Available`。
2. 项目使用原版 IEEEtran.bst 1.14；其 ENTRY 列表没有 `doi`、`eprint` 或 `archivePrefix`。因此 BibTeX 中存在 DOI 并不等于 PDF 会显示 DOI。正式论文保留 `doi` 字段，并通过受支持的 note 字段输出可点击 `doi: ...`。正式版的 DOI 已能定位论文，作者稿下载地址保存在 `archiveurl`，避免同一条同时输出预印本下载链接。
3. 四条会议论文原来缺页码。已向出版方/Crossref 核对：Shared Microexponents 1–13；Pareto MAC 1–7；DeepScaleTool 1–5；MLSys 浮点开销论文 223–239。Bfloat16 的 DOI 为 `10.1109/ARITH.2019.00022`。
4. IEEEtran 的 manual 类型不输出 number；AMD MI455X 的 PID 5158303 改放 howpublished。必要的文档版本、发布机构、文献类型和来源地址保留；没有证据的报告号、会议地点和页码不补造。
5. 作者姓名首字母、标准会议/期刊简称、超过六位作者使用首位作者 et al. 属于 IEEE 格式，不为拉长条目而取消。预印本没有正式卷期页码，按“作者、题名、年份、arXiv 标识、在线来源”列出。
6. 不以一页为本轮优化目标；参考文献内容完整后再处理双栏排版，不缩小字体或删出版信息。

## 一手格式依据

- [IEEE Reference Guide](https://journals.ieeeauthorcenter.ieee.org/wp-content/uploads/sites/7/IEEE_Reference_Guide.pdf?WT.ac=journals)：作者列表规则；Conference Proceedings With DOI；Manuals；Reports；Standard Online；Preprint arXiv；Websites。网页重定向时通过已索引的官方 PDF 章节读取内容。
- [IEEEtran BibTeX 使用说明，v1.14](https://ctan.math.illinois.edu/macros/latex/contrib/IEEEtran/bibtex/IEEEtran_bst_HOWTO.pdf)：非支持字段被忽略；各类型支持字段；URL 控制与期刊标准缩写。
- 仓库 `paper/template/upstream/bibtex/IEEEtran.bst`、README：核对实际字段支持与渲染行为；保持原版样式文件不变。

## 元数据依据

- [Shared Microexponents DOI](https://doi.org/10.1145/3579371.3589351)：CSL-JSON 返回页码 1–13、ISCA 2023，2023-06-17。首次 Crossref 请求被限流，随后 DOI 内容协商成功。
- [Pareto MAC DOI](https://doi.org/10.1109/DAC63849.2025.11132989)：出版方登记页码 1–7，DAC 2025，San Francisco，2025-06-22。
- [DeepScaleTool DOI](https://doi.org/10.1109/ISCAS51556.2021.9401196)：页码 1–5，ISCAS 2021，Daegu，2021-05。
- [MLSys 2021 官方 BibTeX](https://proceedings.mlsys.org/paper_files/paper/333-/bibtex)：卷 3、页码 223–239；保留论文署名拼写。
- [Bfloat16 DOI](https://doi.org/10.1109/ARITH.2019.00022)：ARITH 2019，88–91，Kyoto，2019-06。
- [MiniFloat-NN DOI](https://doi.org/10.1109/ARITH54963.2022.00010)：ARITH 2022，1–8，Lyon，2022-09。

本轮沿用上一轮已核验的其余 DOI、卷期、页码及在线文档链接。保留原始来源和访问记录，不重新引入源代码提交号、实验版本等非书目信息。

## 最终核对

- 29 个引用键及其出现顺序保持不变，正文和图表未修改。
- 作者在本轮期间调整了 TABLE I 的表头、符号和表注，并删去个别空行；这些并发编辑保持原样，不纳入本轮提交。
- 14 条带 DOI 的正式论文均在生成的 `.bbl` 中显示 DOI；15 条正式论文均具备页码，MLSys 无已核实 DOI，使用官方论文集链接。
- 规范、数据手册、报告、网页及六条预印本恢复有效的在线定位字段；网页不再通过 note 重复拼接在线地址。
- `make -C paper pdf` 通过；无未定义引用、重复标签、BibTeX 警告或 overfull。首次并发编译遇到编辑器辅助文件写入冲突，最终稳定编译通过。
- 第 9 页目视检查了参考文献的 DOI、长 URL 换行、双栏和图文边界。保持模板字体、字号、行距及原版 IEEEtran.bst；完整条目仍占一页，该页数是实际排版结果，不是删减信息的目标。正文六页上限警告属于原有稿件篇幅状态。
