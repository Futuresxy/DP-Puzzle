---
title: Timeloop 入门与源码解读
---

<!-- 使用 pandoc --section-divs --mathml --standalone --template=layout.html README.md -o timeloop-report.html 从本目录生成 HTML。 -->

## Timeloop 解决的是什么问题 {#overview}

假设你做了一个 $2\times2$ 的乘加阵列，有四个计算单元。设计评审会问，给定一次矩阵乘法，四个单元能忙多久？片上 SRAM 每拍要读多少？加宽 SRAM 接口能让这次运算快多少？能量花在哪里？RTL 和门级流程可以进一步验证这些问题。Timeloop 把问题提前到架构阶段，用**循环、硬件资源和部件成本**快速比较设计点。

**Model** 计算一份具体映射的性能与成本。**Mapper** 在指定架构上尝试多份映射，用同一个 Model 给候选评分。把 PE 数量、SRAM 容量等物理配置换掉，再对每套配置运行搜索，就开始做架构设计空间探索。原论文把架构空间与同一架构上的映射空间分别处理，便于把硬件变化与调度变化的收益对上。 [Timeloop 原论文 §IV，图 2](https://d1qx31qr3h6wln.cloudfront.net/publications/ISPASS_2019_Timeloop.pdf#page=3)

~~~{=html}
<figure>
<div class="diagram scrollfig">
<svg viewBox="0 0 880 294" role="img" aria-labelledby="system-fig">
<title id="system-fig">算法和架构进入 Mapper 或 Model，循环分析产生活动次数，成本表用于评估面积与能耗</title>
<defs><marker id="flow-head" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 1 1 L 9 5 L 1 9" stroke="#50726f" fill="none" stroke-width="1.5"/></marker></defs>
<rect class="green" x="24" y="27" width="198" height="65" rx="12"/>
<text class="label" x="40" y="55">算法 + 硬件</text>
<text class="small" x="40" y="78">Problem · Architecture</text>
<rect class="neutral" x="24" y="108" width="198" height="65" rx="12"/>
<text class="label" x="40" y="136">固定映射</text>
<text class="small" x="40" y="159">Mapping YAML</text>
<rect class="purple" x="276" y="27" width="206" height="65" rx="12"/>
<text class="label" x="293" y="55">Mapper 搜索</text>
<text class="small" x="293" y="78">构造、筛选、评分</text>
<rect class="green" x="526" y="100" width="328" height="87" rx="12"/>
<text class="label" x="545" y="132">Model 评估</text>
<text class="small" x="545" y="161">循环分析 → 活动次数、容量、周期</text>
<rect class="amber" x="24" y="218" width="294" height="55" rx="12"/>
<text class="label" x="40" y="251">部件单价 ERT / ART</text>
<rect class="purple" x="596" y="217" width="258" height="55" rx="12"/>
<text class="label" x="614" y="250">周期 · 面积 · 能耗</text>
<path class="arrow" marker-end="url(#flow-head)" d="M222 60 H276"/>
<path class="arrow" marker-end="url(#flow-head)" d="M482 60 H580 V100"/>
<path class="arrow" marker-end="url(#flow-head)" d="M222 82 H242 V119 H526"/>
<path class="arrow" marker-end="url(#flow-head)" d="M222 143 H526"/>
<path class="arrow" marker-end="url(#flow-head)" d="M318 246 H526 V178"/>
<path class="arrow" marker-end="url(#flow-head)" d="M724 187 V217"/>
<path class="arrow flowdash" marker-end="url(#flow-head)" d="M596 245 H435 V92"/>
<text class="small" x="448" y="216">把评分反馈给搜索</text>
</svg>
</div>
<figcaption>图 1　核心流程重绘。手里已经有映射就用 Model。要比较循环排法就让 Mapper 搜索。给定候选时，两条路径用同一套模型算账。</figcaption>
</figure>
~~~

这份报告先用一个标量乘加例子解释原生 Timeloop，再看本地 fork 如何把一个运算点换成一笔多精度点积。代码定位到 [NVlabs 上游快照 32370826](https://github.com/NVlabs/timeloop/tree/32370826fdf1aa3c8deb0c93e6b2a2fc7cf053aa)。本地 fork 在该版本上增加了 DP 评测适配，版本为 `899056dd`。配置语法采用这个 checkout 所使用的 v3 接口。 [官方 v3 输入格式](https://timeloop.csail.mit.edu/previous_versions/timeloop-accelergy-v3/timeloop/input-formats)

## 先亲手走完四拍矩阵乘法 {#gemm}

先认识图里的三层存储。DRAM 存整块矩阵，L1 是离计算阵列更近的片上缓冲，这里可用 SRAM 实现。每个 PE 还有一份更小的局部状态，用来保存自己的部分和。把数据从 DRAM 搬到 L1，再由 L1 供给 PE，便于一次上层读取支撑多次运算。

设 A 是 $2\times4$，B 是 $4\times2$，输出 C 是 $2\times2$。$M=2$ 是输出行数，$N=2$ 是输出列数，$K=4$ 是每个输出的求和长度。**MAC** 指一次乘加，**PE** 指一个物理处理单元。本例每个 PE 有一个 MAC 和一份局部累加状态。每个输出需要四次乘加，所以全层有 $M\times N\times K=16$ 次 MAC。给每个输出安排一个 PE，四个 PE 各保留自己的部分和，四拍做完算术。

<div class="equation">C[m,n] ← C[m,n] + A[m,k] × B[k,n]</div>

~~~{=html}
<figure>
<div class="demo">
  <div class="demo-controls">
    <label for="stage">推进 K</label>
    <button type="button" id="stage-prev" disabled>上一拍</button>
    <input type="range" id="stage" min="0" max="3" value="0" step="1" aria-label="K 归约进度">
    <button type="button" id="stage-next">下一拍</button>
    <output for="stage" id="stage-label" aria-live="polite">第 1 / 4 拍</output>
  </div>
  <div class="matrices">
    <div class="matrix-block"><h3>A 的选中列</h3><div class="tbl-matrix ma" style="--cols:4"><span class="picked">1</span><span>2</span><span>3</span><span>4</span><span class="picked">2</span><span>1</span><span>0</span><span>3</span></div></div>
    <div class="eq-sign" aria-hidden="true">×</div>
    <div class="matrix-block"><h3>B 的选中行</h3><div class="tbl-matrix mb" style="--cols:2"><span class="picked">1</span><span class="picked">0</span><span>2</span><span>1</span><span>0</span><span>2</span><span>1</span><span>3</span></div></div>
    <div class="eq-sign" aria-hidden="true">→</div>
    <div class="matrix-block"><h3>四个 PE 的部分和</h3><div class="tbl-matrix mc" style="--cols:2"><span>1</span><span>0</span><span>2</span><span>0</span></div></div>
  </div>
  <div class="pe-math" id="pe-math" aria-live="polite">PE[0,0]　0 + 1 × 1 = 1</div>
</div>
<figcaption>图 2　交互演示。每拍从 A 选一列，从 B 选一行，累加到四个输出。教学用数值在最后一拍得到 C = [[9, 20], [7, 10]]。后面的原生实验用相同形状统计动作。</figcaption>
</figure>
~~~

为什么一拍只需给 A 提供两个数，而阵列却做了四次乘加？同一**输出行**的两个 PE 用的是同一个 A 元素，通过广播共享一次读取。同理，同一**输出列**的两个 PE 共用一个 B 元素。四拍累计，A 和 B 的本级数据读取各为 8 个元素。每个 PE 第一次更新可从零开始，随后三次取回旧部分和。最后四个结果各写回一次。

~~~{=html}
<figure>
<div class="diagram scrollfig">
<svg viewBox="0 0 880 355" role="img" aria-labelledby="arch-fig">
<title id="arch-fig">DRAM、共享 A/B 存储、四个 MAC 和四份局部累加状态</title>
<defs>
<marker id="arch-head" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M 1 1 L 9 5 L 1 9" stroke="#50726f" fill="none" stroke-width="1.5"/></marker>
<marker id="a-head" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M1 1 L9 5 L1 9" stroke="#126962" fill="none" stroke-width="1.5"/></marker>
<marker id="b-head" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M1 1 L9 5 L1 9" stroke="#97571d" fill="none" stroke-width="1.5"/></marker>
</defs>
<rect class="neutral" x="133" y="18" width="609" height="48" rx="10"/>
<text class="label" x="438" y="49" text-anchor="middle">DRAM　存放 A、B 和最终 C</text>
<rect class="green" x="133" y="100" width="281" height="51" rx="10"/>
<rect class="amber" x="461" y="100" width="281" height="51" rx="10"/>
<text class="label" x="273" y="133" text-anchor="middle">L1_A　A 的分块缓冲</text>
<text class="label" x="601" y="133" text-anchor="middle">L1_B　B 的分块缓冲</text>
<path class="arrow" marker-end="url(#arch-head)" d="M273 66 V100 M601 66 V100"/>
<path d="M173 151 V209 M173 209 V283" stroke="#126962" stroke-width="2" fill="none"/>
<path d="M173 209 H263 V221 M173 209 H515 V221 M173 283 H263 V296 M173 283 H515 V296" stroke="#126962" stroke-width="2" fill="none" marker-end="url(#a-head)"/>
<path d="M601 151 V176 H450 V313 M601 176 H700 V313" stroke="#97571d" stroke-width="2" fill="none"/>
<path d="M450 243 H420 M450 313 H420 M700 243 H674 M700 313 H674" stroke="#97571d" stroke-width="2" fill="none" marker-end="url(#b-head)"/>
<g class="purple"><rect x="219" y="221" width="200" height="49" rx="10"/><rect x="473" y="221" width="200" height="49" rx="10"/><rect x="219" y="296" width="200" height="49" rx="10"/><rect x="473" y="296" width="200" height="49" rx="10"/></g>
<g class="small" text-anchor="middle"><text x="319" y="251">PE[0,0]　MAC + C[0,0]</text><text x="573" y="251">PE[0,1]　MAC + C[0,1]</text><text x="319" y="325">PE[1,0]　MAC + C[1,0]</text><text x="573" y="325">PE[1,1]　MAC + C[1,1]</text></g>
<path class="arrow flowdash" marker-end="url(#arch-head)" d="M722 320 H783 V43 H742"/>
<text class="small" x="716" y="346">C 写回</text>
<text class="small" x="62" y="236" style="fill:#126962">A 按行复用</text>
<text class="small" x="601" y="199" style="fill:#97571d">B 按列复用</text>
</svg>
</div>
<figcaption>图 3　教学硬件的逻辑结构。绿色表示 A 向同一行广播，橙色表示 B 向同一列广播。每个紫色位置保留一份局部部分和。虚线表示 C 写回。</figcaption>
</figure>
~~~

## 映射是怎样写成循环的 {#mapping}

**工作负载（problem）**给出维度和数据访问关系。$A[m,k]$ 的地址不含 $n$，于是沿 $N$ 并行的 PE 可以共享 A。$B[k,n]$ 的地址不含 $m$，于是沿 $M$ 并行的 PE 可以共享 B。$C[m,n]$ 的地址不含 $k$，于是 $K$ 的不同迭代更新同一输出。Timeloop 把这种从循环坐标到张量坐标的关系叫**投影（projection）**。这就是工具能从循环推导复用的原因。

**架构（architecture）**声明有几个 PE、每级存储能放多少、每拍能搬多少以及网络如何组织。**映射（mapping）**决定维度怎么分块、循环怎么排序、哪一级保存哪种张量。下例等效于我们给教学例子指定的映射。

~~~text
空间并行 M=2, N=2       # 将四个输出分给四个 PE
    每个 PE 沿 K=4 执行  # 同一个 PE 做四次迭代
        C[m,n] += A[m,k] × B[k,n]
~~~

在 YAML 里，`factors` 给每一层分配循环因子。对于本例的规则分块，同一维度各层的因子乘起来要覆盖该维度。比如 $M=2$ 放在空间层，其余层的 M 因子都为 1。 `permutation` 表达循环顺序，v3 mapping 语法按从内到外读取。 `type: spatial` 的 `split` 决定排列中多少维先映射到 X，其余到 Y。 `datatype: keep / bypass` 决定数据在哪一级驻留或直接经过。容量限制检查**同时在存储中占多少元素**，端口带宽限制检查**每拍服务多少元素**。 [官方映射语法](https://timeloop.csail.mit.edu/previous_versions/timeloop-accelergy-v3/timeloop/input-formats/mapping) · [原生映射解析](https://github.com/NVlabs/timeloop/blob/32370826fdf1aa3c8deb0c93e6b2a2fc7cf053aa/src/mapping/parser.cpp#L242)

<details>
<summary>查看这份模型中真正生效的映射行</summary>

~~~yaml
- {target: Accumulator, type: temporal, permutation: KMN, factors: M=1 N=1 K=4}
- {target: L1_A, type: spatial, permutation: NMK, split: 1, factors: M=2 N=2 K=1}
- {target: Accumulator, type: datatype, keep: [C], bypass: [A, B]}
~~~

第一行让每个输出在累加资源内完成 4 次归约。第二行把 N 放到 X，把 M 放到 Y。第三行规定这个局部状态只保存 C。

</details>

### Mapper 在搜索什么

对于另一种合法安排，可以让 4 个 PE 按同一时刻的 $K$ 位置并行，再把各 PE 的局部和归约到一个输出。但它要求网络支持**跨 PE 归约**，而且同时能处理的输出数也变了。Mapper 枚举的就是这种不同的因子分配、循环顺序、驻留位置组合。先用架构约束缩小空间，再快速检查容量、扇出等条件，最后用 Model 对允许的候选算周期和能量。可以用延迟、能耗或 EDP（能量与延迟的乘积）排序。搜索算法、约束和停止条件决定了它实际看过哪些候选。

**Ruby v3** 增加了带余块的分解。比如 N 长度为 10，物理阵列有 4 列，要求整除时可考虑用 2 列跑 5 轮。允许尾块后可以执行 $4+4+2$，用 3 轮覆盖，末轮只占两列。实际收益还取决于各轮供数、归约与填排。模型配置和 Mapper 所选 mapspace 都需要查当前版本。 [原论文 §V-E](https://d1qx31qr3h6wln.cloudfront.net/publications/ISPASS_2019_Timeloop.pdf#page=5) · [Ruby 论文](https://d1qx31qr3h6wln.cloudfront.net/publications/ISPASS_2022_Ruby.pdf) · [v3 发布说明](https://github.com/NVlabs/timeloop/releases/tag/v3.0)

把四种候选想成同一块芯片的四种用法。没有分到空间轴的循环留给 PE 分批执行。表中每一行都用原生 Model 单独运行，再用原生 Mapper 穷举四个点，选出双轴并行。此时沿 N 共享 A、沿 M 共享 B，两种复用同时生效。

<div class="table-wrap">

| M / N 的空间因子 | 同时计算的输出 | A / B 的 L1 读字数 | 总周期 | 动态能耗 |
| :--- | ---: | :--- | ---: | ---: |
| 1 / 1 | 1 | 16 / 16 | 16 | 372 pJ |
| 2 / 1 | 2 | 16 / 8 | 8 | 356 pJ |
| 1 / 2 | 2 | 8 / 16 | 8 | 356 pJ |
| **2 / 2** | **4** | **8 / 8** | **4** | **340 pJ** |

</div>

四行的 MAC 总数均为 16，物理面积均为 88 µm²。最后一行少读了 16 次 L1，每次 2 pJ，刚好比第一行省 32 pJ。这类受控例子方便定因。换成有更严格带宽、容量或归约约束的架构，空间并行度的增加会付出不同的代价。 [四个实跑点](examples/spatial-candidates.csv) · [搜索输出](examples/evidence/mapper.log.txt) · [原生候选构造与评估代码](https://github.com/NVlabs/timeloop/blob/32370826fdf1aa3c8deb0c93e6b2a2fc7cf053aa/src/applications/mapper/mapper-thread.cpp#L545)

## 延迟怎么算出来 {#latency}

先算计算资源的时间。这个稠密例子有 16 次 MAC，四个 PE 能各做一次 MAC/cycle，因此算术层的基础周期是 $16/4=4$ cycle。再检查每一层存储能否在这段时间完成读和写。A 的 L1 要读取 8 个字，所以要撑住四拍，至少需要 $8/4=2$ word/cycle。本例每个 A 字是 8 bit。其他层的字宽可不同，实际带宽要乘以本层字宽再换算。

现在只把 A 的读上限设成 1 word/cycle。其余架构、映射和计价保持一致。8 个 A 字需要 8 拍，原生报告的算术层仍是 4 拍，A 存储层从 4 拍变成 8 拍，总时间也变成 8 拍。利用率从 $16/(4\times4)=100\%$ 变成 $16/(4\times8)=50\%$。

~~~{=html}
<figure>
<div class="plot">
  <div class="plot-key"><span>A 读上限</span><span>算术层服务时间</span><span>整次运算时间</span></div>
  <div class="plot-row"><span>2 字/拍</span><div class="bar-track"><div class="bar" style="--w:50%">4 拍</div></div><div class="bar-track"><div class="bar" style="--w:50%">4 拍</div></div></div>
  <div class="plot-row"><span>1 字/拍</span><div class="bar-track"><div class="bar" style="--w:50%">4 拍</div></div><div class="bar-track"><div class="bar" style="--w:100%">8 拍</div></div></div>
</div>
<figcaption>图 4　原生 Model 输出，所有条形共用 0–8 cycle 刻度。只收紧 A 侧供数时，算术工作量保持 16 次 MAC，总周期随瓶颈层拉长。</figcaption>
</figure>
~~~

### 源码里是怎样实现的

存储层先用计算基础周期算平均读、写及共享端口需求，再将每个需求与配置上限比较，取最严格的缩放比例。若 A 要 2 word/cycle 而只有 1，服务比例取 $1/2$，层周期为 $\lceil 4/(1/2)\rceil=8$。这一路还有可选的布局与银行冲突因子。顶层在各层服务周期中取最大值，并加上配置的网络填充、排空延迟。本例无额外填排配置。 [BufferLevel 周期计算](https://github.com/NVlabs/timeloop/blob/32370826fdf1aa3c8deb0c93e6b2a2fc7cf053aa/src/model/buffer.cpp#L2540) · [Topology 汇总](https://github.com/NVlabs/timeloop/blob/32370826fdf1aa3c8deb0c93e6b2a2fc7cf053aa/src/model/topology.cpp#L1577)

<div class="callout">

**读到一个周期数时，先问它来自哪个层。** 上面的最大值对应资源可以并行服务的解析近似。若真实设计要等待首个 DMA 块、跨请求 C/D 回授，或发生突发争用，就要核对这些机制有没有进入相应模型。举例来说，增加双缓冲可允许计算与搬运重叠，同时要为两块数据留容量。但原生存储的 `multiple_buffering` 参数体现的是有效容量约束。显式的 DMA 首拍、分块波次和尾部写回需要用匹配目标设计的时序合同表示。 [原论文 §VI-B](https://d1qx31qr3h6wln.cloudfront.net/publications/ISPASS_2019_Timeloop.pdf#page=7) · [多缓冲容量代码](https://github.com/NVlabs/timeloop/blob/32370826fdf1aa3c8deb0c93e6b2a2fc7cf053aa/src/model/buffer.cpp#L493)

</div>

## 面积、能量和功率怎样算 {#cost}

数字 IC 的视角可以用两张表来理解。**活动表**记录这个负载让每一级发生多少次 MAC、读、写或传输，来自循环及映射分析。**单价表**填写一个硬件实例多大、执行一个动作要多少能量，来自工艺标定、仿真、测量或明确的估计。**ART**（Area Reference Table）给出 µm²/实例，**ERT**（Energy Reference Table）给出 pJ/动作。

~~~{=html}
<figure>
<div class="diagram scrollfig">
<svg viewBox="0 0 880 208" role="img" aria-labelledby="pricing-fig">
<title id="pricing-fig">Timeloop 的映射活动次数与 ERT 能耗单价相乘，硬件数量与 ART 面积单价相乘</title>
<defs><marker id="price-head" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M 1 1 L 9 5 L 1 9" stroke="#50726f" fill="none" stroke-width="1.5"/></marker></defs>
<rect class="green" x="21" y="21" width="240" height="69" rx="12"/>
<text class="label" x="39" y="49">映射的访问次数</text><text class="small" x="39" y="73">L1_A 读 8 次，填入 8 次</text>
<rect class="neutral" x="21" y="112" width="240" height="69" rx="12"/>
<text class="label" x="39" y="140">硬件实例数</text><text class="small" x="39" y="164">4 个 MAC，4 个累加资源</text>
<rect class="amber" x="306" y="21" width="249" height="69" rx="12"/>
<text class="label" x="325" y="49">× ERT 每动作能量</text><text class="small" x="325" y="73">读 2 pJ，写 3 pJ</text>
<rect class="amber" x="306" y="112" width="249" height="69" rx="12"/>
<text class="label" x="325" y="140">× ART 每实例面积</text><text class="small" x="325" y="164">单个 MAC 10 µm²</text>
<rect class="purple" x="601" y="21" width="259" height="69" rx="12"/>
<text class="label" x="620" y="49">L1_A 能量 40 pJ</text><text class="small" x="620" y="73">所有层再相加得 340 pJ</text>
<rect class="purple" x="601" y="112" width="259" height="69" rx="12"/>
<text class="label" x="620" y="140">MAC 面积 40 µm²</text><text class="small" x="620" y="164">所有部件合计 88 µm²</text>
<path class="arrow" marker-end="url(#price-head)" d="M261 55 H306 M555 55 H601 M261 146 H306 M555 146 H601"/>
</svg>
</div>
<figcaption>图 5　面积取决于安装的资源数，动态能量取决于发生的动作数。图中的单价为教学参数，次数来自原生输出。</figcaption>
</figure>
~~~

### 面积看安装数量

本例的 4 个 MAC 各 10 µm²，4 个累加资源各 2 µm²，两个 L1 实例各 20 µm²。DRAM 在逻辑裸片外，教学表给它配置 0 µm²。每个 A/B 读写字按示例定义的宽度计。这张表的 DRAM C 更新单价是简化设定，完整模型应给实际输出位宽与传输粒度计价。总面积为 $4\times10+4\times2+2\times20=88$ µm²。即便某个映射只用了一个 MAC，芯片仍安装了四个，所以面积相同。

工程里，SRAM 面积通常要根据容量、字宽、银行和端口重新表征，不能沿用这个示例的单价比较硬件有多大。当前所查原生拓扑的总面积在实例化时汇总各计算和存储层，定制互连的面积需要核对是否已进入这些部件的定义。公开 PAT 的 SRAM 和乘法器面积函数可能返回 **0**，读到这个值时先核对 ERT/ART 及构建配置。 [拓扑面积汇总](https://github.com/NVlabs/timeloop/blob/32370826fdf1aa3c8deb0c93e6b2a2fc7cf053aa/src/model/topology.cpp#L1015) · [公开 PAT](https://github.com/NVlabs/timeloop/blob/32370826fdf1aa3c8deb0c93e6b2a2fc7cf053aa/pat-public/src/pat/pat.cpp#L34)

### 能量看动作次数

对 A 的 L1，一层读出 8 个字、从上级填入 8 个字。一次读计 2 pJ，一次写计 3 pJ，合计 $8\times2+8\times3=40$ pJ。各部件能量按同样方法汇总。表中累加寄存资源每个读取旧部分和 3 次、更新 4 次。DRAM 读取 A/B 共 16 个字，接收 4 次 C 结果更新。互连和地址生成在该教学配置中未单独计价。

<div class="table-wrap">

| 部件 | 本例动作与单价 | 能量 |
| :--- | :--- | ---: |
| 4 个 MAC | 16 次 × 1.5 pJ | 24 pJ |
| 4 个局部累加资源 | 4 × (3 读 + 4 更新) × 1 pJ | 28 pJ |
| L1_A 与 L1_B | 每个 8 读 × 2 pJ + 8 写 × 3 pJ | 80 pJ |
| DRAM | 16 读 × 10 pJ + 4 写 × 12 pJ | 208 pJ |
| **合计** | **16 次 MAC × 21.25 pJ/Compute** | **340 pJ** |

</div>

两个带宽实验的动作次数和动作单价相同，所以得到同样的教学能量。若泄漏项有标定值，运行更久会增加这部分能量。若更宽的口需要复制银行或增加布线，就得为另一套硬件重新提供单价。 [能耗单价表](examples/prices.yaml) · [BufferLevel 的泄漏与活动能量](https://github.com/NVlabs/timeloop/blob/32370826fdf1aa3c8deb0c93e6b2a2fc7cf053aa/src/model/buffer.cpp#L2374)

### 功率要带上时间窗口

功率是单位时间的能量。若假设时钟为 1 GHz，4 cycle 对应 4 ns，8 cycle 对应 8 ns。$P_{\mathrm{avg}}=E/t$，于是本例两种带宽的运行窗口平均功率分别是 **85 mW** 和 **42.5 mW**。这些值反映教学成本模型里的平均活动。峰值功耗预算还要说明并发部件、周期级活动和预留口径，热设计还涉及更长的观察窗口。 [实验汇总](examples/summary.csv)

### Accelergy 和自己的 DC/SAIF 数据怎么接

Accelergy 可用组件描述和估算插件生成 ERT/ART。比如将 SRAM 写成复合组件，为容量、宽度和端口配置属性，再由后端为读写动作计价。原生 C++ 应用可读取外部表，或在支持 Accelergy 的构建与相应架构配置下调用它。教学例子随附手写表，无需安装插件。做自研 DP 时，可用综合结果提供面积，并将真实活动功耗换算成每请求能量，同时记录频率、活动率、精度和工艺条件。 [Accelergy 论文 §2](https://accelergy.mit.edu/paper.pdf#page=3) · [原生应用读取 ERT/ART](https://github.com/NVlabs/timeloop/blob/32370826fdf1aa3c8deb0c93e6b2a2fc7cf053aa/src/applications/model/model.cpp#L109)

## 运行一遍，学会读结果 {#reproduce}

### 固定映射用 Model，搜索映射用 Mapper

有可用的 Timeloop v3 二进制以后，把输入路径写成绝对路径，在独立目录运行。这里的 `gemm.yaml` 有三个块。`problem` 描述矩阵形状和投影，`arch` 描述资源，`mapping` 描述已选循环。 `prices.yaml` 提供该例子的 ERT/ART，Timeloop 会合并同一次命令传入的配置。这里用兼容的平面 `arch` 写法，按由内到外列出存储。描述更复杂的物理层级时，也可用 `architecture` 树组织共享资源和各 PE 的本地部件。Mapper 的输入 `mapper.yaml` 保留同一工作量和架构，用 `mapspace_constraints` 替换手写映射，并设置目标与搜索算法。 [教学模型配置](examples/gemm.yaml) · [教学 Mapper 配置](examples/mapper.yaml)

~~~bash
# 先将 EXAMPLE 指向 HTML 同目录的 examples，工具需在 PATH 中
EXAMPLE=/absolute/path/to/timeloop-report/examples
mkdir -p run-model run-mapper
(cd run-model && timeloop-model "$EXAMPLE/gemm.yaml" "$EXAMPLE/prices.yaml")
(cd run-mapper && timeloop-mapper "$EXAMPLE/mapper.yaml" "$EXAMPLE/prices.yaml")
~~~

安装目录也可能提供 `timeloop-metrics`，可单独查看架构的容量、面积和每次访问能量。

如果使用本地 fork 中的 `bin/timeloop-model`，可用随附脚本运行满带宽和减半带宽两组。另一个脚本在原生 Mapper 可用时重跑四个候选，并把 Mapper 导出的映射交回 Model 复算。源码安装、ISL/Barvinok 依赖和共享库设置见 [官方 v3 安装说明](https://timeloop.csail.mit.edu/previous_versions/timeloop-accelergy-v3/timeloop/installation)。

~~~bash
# 进入报告文件所在目录运行
bash examples/run.sh /path/to/timeloop /tmp/timeloop-model-demo
TIMELOOP_MAPPER=/path/to/timeloop-mapper \
  bash examples/run-mapper.sh /path/to/timeloop /tmp/timeloop-mapper-demo
~~~

<div class="table-wrap">

| 文件 | 第一遍看什么 |
| :--- | :--- |
| `*.map.txt` | 循环在哪一级展开，哪些张量在该级驻留。在例子里 M → Y，N → X，K 在每个 PE 内时序执行。 |
| `*.stats.txt` | 先看合计 `Computes`、`Cycles` 和利用率，再从各层找 SRAM 利用、A/B 读写、每层周期和带宽限制。 |
| `timeloop-mapper.map.yaml` | Mapper 选出的可复用映射。和原始 problem、arch、ERT/ART 一起交给 Model。 |
| Mapper 日志 | 候选空间大小、所用搜索算法与当前最佳。保存日志有助于判断比较实际覆盖了哪些调度。 |

</div>

**小例子注意单位。** 摘要把面积以 mm²、能量以 µJ 显示并舍入。本例 88 µm² 和 340 pJ 在摘要中都可能显示 `0.00`。各部件行给细单位，末尾 `fJ/Compute` 保留了每动作能量。1 pJ 等于 1000 fJ。本例末尾总值 21250 fJ/Compute，乘 16 个计算动作就能还原总能量。 [原生满带宽输出](examples/evidence/bw2.stats.txt) · [原生减半带宽输出](examples/evidence/bw1.stats.txt) · [原生选出的映射](examples/evidence/best.map.yaml)

## 沿真实工程追一次调用 {#source}

用教学例子观察源码时，从入口一直追到报告字段。主线围绕三件事。从配置建立循环和机器，从循环算出每层活动量，再把活动换成成本。研究映射搜索时，沿同一条评估链回到 Mapper 的候选循环。

<div class="table-wrap">

| 代码入口 | 顺着它看什么 |
| :--- | :--- |
| [`src/applications/model/model.cpp`](https://github.com/NVlabs/timeloop/blob/32370826fdf1aa3c8deb0c93e6b2a2fc7cf053aa/src/applications/model/model.cpp#L93) | 加载 problem/arch、ERT/ART 与 mapping，实例化并运行 Engine。 |
| [`src/mapping/parser.cpp`](https://github.com/NVlabs/timeloop/blob/32370826fdf1aa3c8deb0c93e6b2a2fc7cf053aa/src/mapping/parser.cpp#L242) | 将 YAML 的循环因子、排列、空间分轴和数据驻留转换为内部循环与数据掩码。 |
| [`src/model/engine.cpp`](https://github.com/NVlabs/timeloop/blob/32370826fdf1aa3c8deb0c93e6b2a2fc7cf053aa/src/model/engine.cpp#L86) → [`src/loop-analysis/nest-analysis.cpp`](https://github.com/NVlabs/timeloop/blob/32370826fdf1aa3c8deb0c93e6b2a2fc7cf053aa/src/loop-analysis/nest-analysis.cpp#L325) | Engine 启动循环分析。可以从 `ComputeDeltas` 和 `CollectWorkingSets` 追踪递归求数据集合、复用和搬运。 |
| [`src/model/topology.cpp`](https://github.com/NVlabs/timeloop/blob/32370826fdf1aa3c8deb0c93e6b2a2fc7cf053aa/src/model/topology.cpp#L1345) | 将循环层的分析结果按 keep/bypass 归到真实存储层，调用算术、存储与网络组件，汇总报告。 |
| [`src/model/arithmetic.cpp`](https://github.com/NVlabs/timeloop/blob/32370826fdf1aa3c8deb0c93e6b2a2fc7cf053aa/src/model/arithmetic.cpp#L346) 与 [`src/model/buffer.cpp`](https://github.com/NVlabs/timeloop/blob/32370826fdf1aa3c8deb0c93e6b2a2fc7cf053aa/src/model/buffer.cpp#L2540) | 对照算术动作、读写能耗、容量和带宽节流分别进入哪些公式。 |
| [`src/applications/mapper/mapper-thread.cpp`](https://github.com/NVlabs/timeloop/blob/32370826fdf1aa3c8deb0c93e6b2a2fc7cf053aa/src/applications/mapper/mapper-thread.cpp#L545) | 追踪候选编号如何构造成映射、怎样快速预筛，再复用 Engine 评分。 |

</div>

循环分析为什么能省时间？假定上一块用过 A 地址集合 `{0,1,2,3}`，下一块需要 `{2,3,4,5}`。若两个 tile 之间保留 A，下一块只需要从上层新取 `{4,5}`。沿空间轴，如果两个 PE 同时需要地址 2，网络可允许一次上层读取后组播给两个位置。真实工具根据投影得到张量工作集，并用集合差和规则循环的重复性推导计数。这个分析是访问次数的来源。 [原论文 §VI-A，图 7](https://d1qx31qr3h6wln.cloudfront.net/publications/ISPASS_2019_Timeloop.pdf#page=6)

## 接入多精度 DP 时，改哪几层 {#dp}

本地 fork 的做法是把一个 PE 的计算动作定义成**一笔原生点积请求**。空间的一个坐标仍负责一个 $C[m,n]$，$K$ 改用以原生点积长度打包的 $T$ 轴。一次原生 Timeloop `Dot` 对应一对 A/B 向量和一个部分和。若硬件能在一笔 MXFP4 请求里处理 128 个元素，GEMM 的 $K=256$ 在该输出位置就有两笔请求。原生程序核对每个阵列子块的点积数、存储访问和组播关系。 [本地 GroupedDot 后端](../../../../DP-Ratio/timeloop/src/applications/dp-ratio/backend.py)

~~~{=html}
<figure>
<div class="diagram scrollfig">
<svg viewBox="0 0 880 239" role="img" aria-labelledby="dp-fig">
<title id="dp-fig">同样 8192 MAC 每周期，K 方案每位置计算更长的向量，N 方案启用更多输出列</title>
<defs>
<pattern id="dp-unified" width="21" height="9" patternUnits="userSpaceOnUse"><rect width="18" height="7" rx="1" fill="#70aa9e"/></pattern>
<pattern id="dp-mx4" width="21" height="9" patternUnits="userSpaceOnUse"><rect width="18" height="7" rx="1" fill="#b591d4"/></pattern>
</defs>
<rect class="neutral" x="18" y="12" width="408" height="205" rx="12"/>
<rect class="neutral" x="445" y="12" width="416" height="205" rx="12"/>
<text class="label" x="38" y="47">K 扩展</text>
<text class="small" x="38" y="75">16 行 × 4 列</text><text class="small" x="38" y="101">每位置原生 K = 128</text><text class="small" x="38" y="153">更长的输入包</text><text class="small" x="38" y="178">更少的 C/D 回授</text>
<svg x="248" y="44" width="84" height="144" viewBox="0 0 84 144"><rect width="84" height="144" fill="url(#dp-unified)"/></svg>
<text class="label" x="466" y="47">N 扩展</text>
<text class="small" x="466" y="75">16 行 × 8 活动列</text><text class="small" x="466" y="101">每位置原生 K = 64</text><text class="small" x="466" y="153">更多输出复用 A</text><text class="small" x="466" y="178">更多的累加上下文</text>
<svg x="675" y="44" width="168" height="144" viewBox="0 0 168 144"><rect width="84" height="144" fill="url(#dp-unified)"/><rect x="84" width="84" height="144" fill="url(#dp-mx4)"/></svg>
</svg>
</div>
<div class="diagram-key"><span><span class="key" style="background:#70aa9e"></span>多精度 DP</span><span><span class="key" style="background:#b591d4"></span>MXFP4 专用 DP</span></div>
<figcaption>图 6　1:2:8 配比的两种物理构造在 MXFP4 下均为 8192 MAC/cycle。每一个小格对应一个物理 DP 及其输出位置。</figcaption>
</figure>
~~~

**原生统计与实际 DP 时序之间还有一层。** Fork 的适配器把 Timeloop 的抽象步转换成同步行列广播事件，使用实测 DP 的 L8 和 II=1，并为每个输出保留一个 FP32 累加上下文。上一笔结果返回后，同一输出才能发射下一笔。A/B 按各自的格式与 scale 字节计费。对 MXFP4，原生 K64 是 32 B 数据加 2 B scale，K128 是 64 B 数据加 4 B scale。最后在端口级加入争用停顿、L1 分块和 DMA/HBM 波次，并用实测 DP 与外围部件估计计价。 [本地事件回放](../../../../DP-Ratio/timeloop/benchmarks/dp_ratio/dp_ratio_bench/system.py) · [本地部件成本](../../../../DP-Ratio/timeloop/benchmarks/dp_ratio/dp_ratio_bench/core_cost.py)

<div class="table-wrap">

| 复跑同一个 $M=16,N=8,K=256$ 的 MXFP4 GEMM | K 扩展 | N 扩展 |
| :--- | ---: | ---: |
| 每个输出的原生点积请求数 | 2 | 4 |
| 覆盖整个输出需几个阵列子块 | 2 | 1 |
| 原生 Timeloop 每个子块的抽象周期 | 2 | 4 |
| 覆盖整个输出的阵列服务时隙，计 L8 与写回事件 | 34 | 33 |
| 整个 GEMM 的 L0 A 读取，含 scale | 4352 B | 2176 B |
| 整个 GEMM 的内部 C/D 回授读写 | 1536 B | 3584 B |

</div>

这组小实验的阵列服务允许足够大的端口，并暂不加入 HBM 时间，便于看到结构差异。N 扩展节省 A 读取，K 扩展降低 C/D 回授。端口带宽收紧后，这两个机制可能导向不同的时延排序。当前 fork 的系统扫参对每个配置调用固定映射的 `timeloop-model`，再由共享系统模型调度和计价。它用的是原生分块访问验证和本地 DP 时序，形成一套可复查的混合建模。硬件若进一步确定组间广播、部分和交错或积累转发，适配层的发射与回授日历就有了明确的更新位置。 [本地配比系统研究](../../../../DP-Ratio/bottom_up_results.md)

## 论文到底验证了什么 {#evidence}

**Timeloop 2019 的一个观察是，同一架构上的映射足以改变设计结论。** 原论文图 1 在类似 NVDLA 的 1024-MAC 架构上固定 VGG 的一个卷积层。图中约 48 万个候选的性能都在峰值附近 5% 内，能效却相差近 19 倍。论文将差异归因于存储占用、组播和循环排法带来的复用。比较两个阵列时，给双方同等的映射搜索机会，比直接比较阵列峰值更有解释力。 [Timeloop 原论文图 1](https://d1qx31qr3h6wln.cloudfront.net/publications/ISPASS_2019_Timeloop.pdf#page=2)

**论文的误差数字要连同比较对象一起看。** 107 个 DeepBench 工作负载的能量估算距类 NVDLA 参考模型 8% 内。另一组合成负载中，估计周期是参考周期的 78%–99%，均值 95%。较低的比例与硬件的数据布局和搬运次序引发的额外停顿有关。Accelergy 论文报告了一个 Eyeriss 的 65 nm 布局对照，特定负载下总能量与参考值相差 5% 内。这些试验使用当时的硬件配置和各自的参数标定。 [Timeloop §VII，图 8–10](https://d1qx31qr3h6wln.cloudfront.net/publications/ISPASS_2019_Timeloop.pdf#page=8) · [Accelergy §5，图 6–7](https://accelergy.mit.edu/paper.pdf#page=7)

结合本地研究，可以把证据沿三步对账。先用小矩阵核对映射和每层读写数，再用受控带宽或 K/N 对照核对周期的瓶颈来源，最后把真实 DP 的 PPA、存储宏和网络单价代进去。组间传输、相关回授和低利用率的误差会改变边界附近的排序。把面积、延迟、能耗按同一口径列出，有助于看清哪个候选值得进一步用 RTL 或实测校准。

### 阅读顺序与复跑材料

1. [Parashar 等，Timeloop 原论文，ISPASS 2019](https://d1qx31qr3h6wln.cloudfront.net/publications/ISPASS_2019_Timeloop.pdf)，先读图 1、图 2，再读 §V 的输入和搜索、§VI 的性能/能量模型、§VII 的验证。 [DOI](https://doi.org/10.1109/ISPASS.2019.00042)
2. [Wu、Emer、Sze，Accelergy 原论文，ICCAD 2019](https://accelergy.mit.edu/paper.pdf)，先看图 3 两条数据路径，再看 §5 的校准实验。 [Accelergy 源码](https://github.com/Accelergy-Project/accelergy)
3. [Horeni 等，Ruby 原论文，ISPASS 2022](https://d1qx31qr3h6wln.cloudfront.net/publications/ISPASS_2022_Ruby.pdf)，理解规则分块进入尾块后，映射候选及成本估计怎样变化。 [上游 GitHub](https://github.com/NVlabs/timeloop) · [官方 v3 手册](https://timeloop.csail.mit.edu/previous_versions/timeloop-accelergy-v3/timeloop)
4. [本地实验 CSV](examples/summary.csv)、[候选四点](examples/spatial-candidates.csv)及上面的原生日志对应这份报告的教学数据。使用的 `timeloop-model` 二进制 SHA-256 为 `dc295317501b8943cf96b99bfcd5df0c7fbd53d59d753e52d76ebaa20a70e031`。Mapper 入口用同一工作树的原生 C++ 与已有共享库链接。示例面积、能耗单价为教学设定，周期和访问来自上述两个原生二进制。
