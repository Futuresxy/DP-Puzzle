# Terminology — architecture, digital IC, LLM hardware

Use the **English** column as written; the *collocation* column gives the form that appears in
published DAC/ICCAD/ISCA/TCAD papers in this folder. Do not paraphrase a term of art.

**Consistency rule:** keep one English term per Chinese concept for the whole document. Build
a two-column list while translating, and grep it before returning the text.

---

## 1. Architecture

| English | 中文 | Attested collocation |
|---|---|---|
| accelerator | 加速器 | DNN accelerator; energy-efficient accelerator |
| processing element (PE) | 处理单元 | dot-product-accumulator-based PE |
| PE array | 处理单元阵列 | 64-PE array; reconfigurable PE array |
| systolic array | 脉动阵列 | weight-stationary systolic array |
| dataflow | 数据流（调度方式） | weight-stationary dataflow; output-stationary dataflow |
| spatial architecture | 空间架构 | multi-precision spatial architecture |
| tiling | 分块 | tile size; tiling scheme; tiled manner |
| data reuse | 数据复用 | high data reuse |
| on-chip buffer | 片上缓存 | on-chip buffer size |
| scratchpad | 暂存存储器 | tiered scratchpads; L1 scratchpad |
| register file | 寄存器堆 | register file access energy |
| memory hierarchy | 存储层次 | two-tiered memory hierarchy |
| off-chip memory | 片外存储器 | off-chip memory access |
| DRAM traffic | DRAM 访存流量 | reduce DRAM traffic |
| memory footprint | 存储占用 | memory footprint reduction |
| bandwidth | 带宽 | bandwidth requirement; HBM bandwidth |
| roofline model | 屋顶线模型 | roofline model; naive roofline model |
| memory-bound | 访存受限 | remains memory-bound |
| compute-bound | 计算受限 | compute-bound region |
| design space exploration (DSE) | 设计空间探索 | extensive DSE |
| cycle-accurate simulation | 周期精确仿真 | cycle-accurate simulator |
| system-on-chip (SoC) | 片上系统 | flagship mobile SoC |
| network-on-chip (NoC) | 片上网络 | connected through a NoC |
| processing-in-memory (PIM) | 存内计算（存储内计算） | PIM architecture |
| compute-in-memory (CIM) | 存算一体 | CIM macro |
| near-memory computing | 近存计算 | near-memory processing |
| sparsity | 稀疏性 | 2:4 structured sparsity; exploit sparsity |
| pipelining | 流水化 | software pipelining; automated pipelining |
| double buffering | 双缓冲 | double buffering to overlap computation and data movement |
| prefetch | 预取 | node-centric data prefetcher; prefetch layer weights |
| instruction set architecture (ISA) | 指令集架构 | RISC-V vector ISA extension |
| tensor core | 张量核心 | Tensor Core Unit (TCU) |
| GEMM | 通用矩阵乘法 | GEMM tiles; GEMM kernel |
| multiply-accumulate (MAC) | 乘累加 | MAC operation; MAC unit |
| operand | 操作数 | operand bitwidth |
| throughput | 吞吐率 | peak throughput; effective throughput |
| utilization | 利用率 | core utilization; hardware utilization |
| latency | 时延 | 4-cycle latency; end-to-end latency |
| speedup | 加速比 | 2.3× speedup over |
| overhead | 开销 | area overhead; energy overhead |

## 2. Digital IC design

| English | 中文 | Attested collocation |
|---|---|---|
| register-transfer level (RTL) | 寄存器传输级 | tapeout-ready RTL |
| high-level synthesis (HLS) | 高层次综合 | HLS-derived multiplier |
| synthesis | 综合 | push the design through synthesis |
| place-and-route (P&R) | 布局布线 | full place-and-route flow |
| post-layout | 版图后 | post-layout area and power |
| signoff | 签核 | signoff RC extraction |
| standard cell | 标准单元 | standard cell library |
| technology node | 工艺节点 | 65 nm to 10 nm nodes |
| tape-out | 流片 | tapeout-ready design |
| timing closure | 时序收敛 | improves timing closure |
| close timing | 时序收敛（动词） | closes timing at 1 GHz post-route |
| target frequency | 目标频率 | 1 GHz target |
| critical path | 关键路径 | short critical path |
| fanout | 扇出 | lower fanout at every stage |
| corner | 工艺角 | SS 0.72 V / 125 °C corner |
| Monte Carlo | 蒙特卡洛 | Monte Carlo experiments |
| PPA | 功耗-性能-面积 | PPA comparison; PPA trade-offs |
| energy efficiency | 能效 | TOPS/W; pJ/op |
| area efficiency | 面积效率 | TOPS/mm² |
| SRAM macro | 静态存储宏单元 | SRAM access energy |
| latch | 锁存器 | latch-based memory |
| flip-flop | 触发器 | flip-flop usage |
| clock gating | 时钟门控 | automatic clock gating; selective lane clock gating |
| pipeline stage | 流水级 | 4-stage pipeline |
| datapath | 数据通路 | floating-point datapath |
| bit-serial / bit-parallel | 位串行 / 位并行 | bit-serial manner; bit-parallel architecture |
| FPGA LUT | FPGA 查找表 | LUT reduction |
| DSP block | DSP 硬核 | DSP block usage |
| workaround | 折中方案 | (avoid; use *tradeoff*) |

## 3. Arithmetic and microarchitecture

| English | 中文 | Attested collocation |
|---|---|---|
| multiplier | 乘法器 | class-wise shared multiplier |
| adder tree | 加法树 | shared adder tree |
| reduction tree | 归约树 | shared reduction tree |
| prefix tree | 前缀树 | parallel prefix tree |
| Wallace tree | 华莱士树 | Wallace tree multiplier |
| carry-save adder (CSA) | 保留进位加法器 | carry-save adder |
| carry-propagate adder (CPA) | 进位传播加法器 | carry-propagate adder |
| Booth encoding / recoding | 布斯编码 | radix-4 Booth recoding |
| partial product | 部分积 | halve the partial products |
| accumulator | 累加器 | FP32 accumulator |
| alignment shifter | 对齐移位器 | alignment shifter to align the product mantissa |
| barrel shifter | 桶形移位器 | baseline barrel shifter |
| normalization | 规格化 | deferred normalization and rounding |
| rounding | 舍入 | round-to-nearest-even (RNE); rounding-to-zero (RZ) |
| sticky bit | 粘滞位 | per-lane sticky bits |
| subnormal | 次正规数 | subnormal handling |
| denormal | 非规格化数 | (prefer *subnormal* in IEEE context) |
| shared logic | 共享逻辑 | format-wise shared logic |
| dynamic range | 动态范围 | dynamic range of a group |
| resolution | 分辨率 | (not a substitute for *precision*) |

## 4. LLM workloads, quantization, and number formats

### 4.1 Workload and quantization

| English | 中文 | Attested collocation |
|---|---|---|
| LLM inference | 大语言模型推理 | accelerate LLM inference |
| prefill / decoding | 预填充 / 解码 | prefill is compute-bound; decoding is memory-bound |
| post-training quantization (PTQ) | 训练后量化 | PTQ accuracy |
| weight-only quantization | 仅权重量化 | 4-bit weight-only quantization |
| weight-activation quantization | 权重-激活量化 | W8A8 weight-activation quantization |
| per-tensor / per-channel / per-group / per-block | 逐张量 / 逐通道 / 逐组 / 逐块 | per-group weight quantization |
| symmetric / asymmetric quantization | 对称 / 非对称量化 | asymmetric quantization with a zero-point |
| scale / scaling factor | 缩放因子 | shared scaling factor |
| zero-point | 零点 | 8-bit zero-point per group |
| clipping threshold | 裁剪阈值 | optimize the clipping threshold |
| round-to-nearest (RTN) | 最近邻舍入 | RTN quantization |
| calibration | 校准 | calibrate each model with 512 samples |
| outlier | 离群值 | outlier weight values |
| dequantization | 反量化 | per-group dequantization |
| quantization error | 量化误差 | reduce the quantization error |
| mixed precision | 混合精度 | mixed-precision GEMV |
| model compression | 模型压缩 | on-device LLM compression |

### 4.2 Number formats and arithmetic

| English | 中文 | Attested collocation |
|---|---|---|
| FP32 / FP16 / BF16 | 单精度 / 半精度 / 脑浮点 | FP32 accumulator |
| TF32 | 张量浮点 32 | 8-bit exponent, 10-bit fraction |
| FP8 E4M3 / E5M2 | 8 位浮点 | E4M3: 4 exponent bits, 3 mantissa bits |
| FP6 / FP4 / FP3 | 6/4/3 位浮点 | FP4 micro-formats E2M1 and E1M2 |
| INT8 / INT4 | 8/4 位整数 | per-group INT4 asymmetric |
| MXFP8 / MXFP6 / MXFP4 / MXINT8 | 微缩放格式族 | block size of 32 elements, shared exponent |
| shared exponent (E8M0) | 共享阶码 | one E8M0 exponent per 32-element block |
| block floating point (BFP) | 块浮点 | a group shares one exponent |
| microscaling (MX) | 微缩放 | MX dot product |
| precision-scalable | 精度可扩展 | precision-scalable MAC |
| precisionscalability | 精度扩展性 | 1D / 2D precision scalability |
| dot product unit | 点积单元 | 4-input FP8 dot product unit |
| mantissa / significand | 尾数 / 有效数 | mantissa bit-width |
| exponent / exponent bias | 阶码 / 阶码偏置 | exponent bias B |
| hidden bit | 隐含位 | implicit 1 (hidden bit) |
| subnormal | 次正规数 | subnormal handling |
| sticky bit | 粘滞位 | per-lane sticky bits |
| round-to-nearest-even (RNE) | 就近舍入到偶数 | IEEE-754 default rounding |
| stochastic rounding (SR) | 随机舍入 | unbiased stochastic rounding |
| truncation | 截断 | truncation of the pre-aligned mantissa |

### 4.3 Metrics

| English | 中文 | Attested collocation |
|---|---|---|
| accuracy | 精度（模型效果） | without loss in accuracy |
| numerical accuracy | 数值精度 | preserve numerical accuracy |
| perplexity | 困惑度 | WikiText perplexity (lower is better) |
| zero-shot | 零样本 | under the zero-shot setting |
| bitwidth | 位宽 | weight bitwidth scalability |
| area overhead | 面积开销 | 6.5% more area overhead |
| energy per MAC | 单次乘加能耗 | pJ/MAC; fJ/op |
| TOPS/W / TOPS/mm² | 能效 / 面积效率 | figures of merit |
| tokens/s | 每秒 token 数 | throughput-oriented design |
| time-to-first-token (TTFT) / time-between-tokens (TBT) | 首 token 时延 / token 间隔 | service-level metric |
| memory bandwidth | 内存带宽 | sensitive to memory bandwidth |
| Pareto frontier | 帕累托前沿 | Pareto-optimal design point |
| normalized to | 归一化到 | normalized to an 8-GPU node |
| ablation study | 消融实验 | ablation study on … |

**Reporting conventions in this subfield:** state the model, the quantization recipe, and the
evaluation harness together — `zero-shot accuracy of Llama-3-8B under RTN, evaluated with
LM-Evaluation-Harness`. Never report perplexity without the dataset (WikiText-2 vs C4 differ
by ~1 point) and never report a hardware gain without the accuracy delta at the same time.

## 5. Evaluation vocabulary

| English | 中文 | Note |
|---|---|---|
| baseline | 基线 | name it; never "the baseline method" without a name |
| state-of-the-art (SOTA) | 最先进 | avoid as an adjective on your own work |
| ablation study | 消融实验 | report what each mechanism contributes |
| sensitivity analysis | 敏感性分析 | vary one parameter |
| normalized to | 归一化到 | `normalized to 28 nm` — always state the basis |
| iso-area / iso-throughput | 等面积 / 等吞吐 | strong comparison framing |
| at the cost of | 以…为代价 | states a tradeoff in one phrase |
| accuracy loss | 精度损失 | `with 0.3% accuracy loss` |
| perplexity | 困惑度 | `perplexity rises by 0.8` |
| zero-shot accuracy | 零样本准确率 | |
| throughput per watt | 每瓦吞吐 | use TOPS/W |
| energy per MAC | 单次乘加能耗 | pJ/MAC |
| break-even point | 盈亏平衡点 | |
| order-of-magnitude | 数量级 | `an order of magnitude lower` |

## 6. Translation traps (the ones that get papers rejected)

| 中文 | Naive / wrong | Correct | Why |
|---|---|---|---|
| 精度（模型） | precision | **accuracy** | precision = bit precision / reproducibility |
| 精度（位宽） | accuracy | **bit precision**, **bitwidth** | |
| 算力 | computing power | **throughput**, **compute** | 算力 is not a physical power |
| 功耗 | power consumption ✓ | **power** | 功耗 ≠ energy |
| 能耗 | energy consumption ✓ | **energy** | energy = power × time |
| 带宽 | frequency band | **bandwidth** | |
| 时延 | time delay | **latency** | |
| 吞吐 | throughput ✓ | **throughput** | not "swallow" |
| 面积 | area ✓ | **area** | report mm², not "size" |
| 开销 | cost | **overhead** (extra), **cost** (total) | 面积开销 = area overhead |
| 访存 | visiting memory | **memory access** | |
| 数据流 | data stream | **dataflow** | |
| 流水线 | flow line | **pipeline** | |
| 阵列 | matrix | **array** | |
| 位宽 | bit width ✓ | **bitwidth** (one word) | be consistent |
| 微缩放 | micro scaling | **microscaling (MX)** | OCP standard term |
| 块浮点 | block float | **block floating point (BFP)** | |
| 共享指数 | shared index | **shared exponent** | |
| 尾数 / 阶码 | tail number / order code | **mantissa (significand) / exponent** | |
| 定点 | fixed point ✓ | **fixed point** | |
| 无损 / 有损 | no loss / lossy ✓ | **lossless / lossy** | |
| 无损精度 | lossless accuracy | **no accuracy loss** | |
| 端到端 | end to end | **end-to-end** (attributive) | |
| 权重量化 | weight quantization ✓ | **weight-only quantization** (when only weights) | |
| 激活量化 | activation quantization ✓ | **weight-activation quantization** (W8A8) | |
| 逐通道 / 逐张量 | per passage | **per-channel / per-tensor** | |
| 离群值 | leaving group value | **outlier** | |
| 校准 | calibration ✓ | **calibration** | |
| 反量化 | de-quantization ✓ | **dequantization** | one word |
| 稀疏化 | sparsification | **pruning**, **sparsity exploitation** | |
| 混合精度 | hybrid precision | **mixed precision**; capability = **multiple-precision / multi-format / precision-scalable** | *hybrid* never means mixed precision here |
| 降低 N 倍 | reduce N times | **N× lower**, **reduced by a factor of N** | 中文"降低 1.2 倍" ≠ reduce 1.2 times |
| 达到 SOTA | reach the forefront | **state-of-the-art (SOTA)**; *frontier* only for Pareto | |
| 硬件协同设计 | hardware cooperation design | **hardware-software co-design** | |
| 可重构 | reconfigurable ✓ | **reconfigurable** | |
| 精度可扩展 MAC | precision stretchable MAC | **precision-scalable MAC (PSMA)** | hyphenated |
| 归一化 | normalization ✓ | **normalization** | not *unification* |

## 7. Verb + noun collocations (use these, not literal verbs)

| 中文 | Use | Not |
|---|---|---|
| 利用稀疏性 | **exploit / leverage sparsity** | use the sparsity |
| 缓解访存瓶颈 | **alleviate the memory bottleneck** | ease the memory problem |
| 隐藏时延 | **hide the latency** | conceal the delay |
| 分摊开销 | **amortize the cost** | share the overhead |
| 重叠计算与访存 | **overlap computation with memory access** | make computation and memory overlap |
| 降低访存流量 | **reduce memory traffic** | decrease the visit amount |
| 承担开销 | **incur overhead** | bear the cost |
| 关闭时序 | **close timing** | complete the time sequence |
| 归一化到同一工艺 | **normalize to the same technology** | unify to the same process |
| 饱和（提升不再明显） | **the improvement saturates** | the gain is not obvious |
| 桥接差距 | **bridge the gap** | connect the difference |
| 提高利用率 | **improve / raise utilization** | increase the using rate |
| 支持多种精度 | **support multiple precisions** | support many accuracies |
| 保持数值精度 | **preserve numerical accuracy** | keep the numerical precision |
| 引入额外开销 | **introduce overhead** | bring extra cost |
| 取得…加速 | **achieve a …× speedup** | obtain … times acceleration |

## 8. Acronym discipline

- Define at first use in the abstract **and** again at first use in the body (IEEE requires it
  for the body even if the abstract defined it).
- Expand only once per document; thereafter acronym only.
- Do not define acronyms used once — spell them out.
- Standard field acronyms that need no definition in this community: CPU, GPU, DRAM, SRAM,
  CMOS, RTL, MAC, SoC, ISA, NoC, DNN, CNN, LLM, FPGA, ASIC, DSP, HBM, TOPS, PPA, SOTA.
- Hyphenation inside compounds: `8-bit`, `4-bit`, `FP8`, `INT4`, `MXFP4`, `E8M0`.
- Format names are written closed: `FP16`, `BF16`, `FP8 E4M3`, `MXINT8`, `E8M0`.
