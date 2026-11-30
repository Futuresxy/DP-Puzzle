# dp_top 分层随机向量

首批语料固定为基础 `dp_top`，`K_FP16=16`，原生 T8/H16/Q32/E64/INT8 K32。H、Q、E 并行度为 1:2:4。仿真采用 `LOCAL_W=29`、`GLOBAL_W=40`，分别对应 29 位 lane 幅值和 39 位 DP 全局移位幅值。每个格式 10,000 笔，合计 110,000 笔。

## 样本分配

每种格式使用五个固定种子，每个种子 2,000 笔，顺序保存于同一份语料。种子为 20261130–20261134，各格式独立初始化随机流。样本按输入特征分配，输出分类另做统计。

| 分层 | 每种浮点格式 | 生成方式 |
| --- | ---: | --- |
| 常用正规数 | 4,000 | 每笔选一个偏置附近的中心指数，各元素有小幅指数扰动，符号和尾数独立抽样 |
| 正规数对齐 | 2,000 | 在 T/H/Q 同组放置一对具有指定可表示指数差的乘积，C 指数使用移位边界附近的差值。E 通过合法块 scale 和 C 激发全局对齐 |
| 正规数边界 | 1,000 | 在随机位置插入最小或最大正规指数附近的 A/B，或改变 C 指数。HiF4 测低端和高端有限码 |
| A/B 次正规数或低端值 | 1,000 | 交替注入 A/B，覆盖最小、最大和随机次正规尾数。既有独立小乘积，也有与正规项共存的请求。HiF4 使用小非零定点码 |
| C 次正规数 | 1,000 | 覆盖 FP32 C 的次正规编码，分别与零点积和多个非零乘积组合 |
| FP32 渐进下溢 | 500 | 对 TF32/BF16/MX 构造能产生 2⁻¹⁵⁰、2⁻¹⁴⁹、2⁻¹²⁶ 及其邻近指数的单乘积。FP16/NVFP4/HiF4 以零点积与边界 C 组合 |
| 零 | 200 | 正负零、全零、组内零和部分槽为零 |
| 无穷大 | 150 | 支持元素 Inf 的格式测试有限数乘 Inf、零乘 Inf、跨组异号 Inf 和与 C 的异号 Inf。其余格式通过 C 测 Inf |
| NaN | 150 | 在允许的 A/B、C 或 scale 位置注入，支持的格式分别测试 qNaN 和 sNaN |

INT8 另有 9,000 笔全编码随机请求和 1,000 笔整数边界请求。边界包括 −128、127、INT32 上下界和双向回绕。主套件没有专门构造灾难性消去分层，混合符号随机请求自然发生的抵消保留。

## 块 scale

参考 Vortex TCU FEDP 测试中的两档抽样。每次 scale 抽样以 1/2 概率取近 1 编码区间，否则从全部有限编码均匀抽样。A/B 和各逻辑块独立抽样，NaN 在专门分层注入。FP32 输出边界分层使用确定的 scale 指数构造最低位权重。

| Scale 格式 | 近 1 编码 | 全部有限编码 | NaN |
| --- | --- | --- | --- |
| MX E8M0 | 119–135 | 0–254 | 0xff |
| NVFP4 非负 E4M3 | 0x30–0x48 | 0x00–0x7e | 0x7f |
| HiF4 E6M2 | 指数域 40–56，尾数域 0–3 | 0x00–0xfe | 0xff |

打包沿用 [DP 逻辑块和广播规则](../../../src/spec/dp/dptop/layout-and-scales.md#3-scale-分组)。Q32、MXFP4、NVFP4、HiF4 分别按 32、32、16、64 个元素共享 scale。HiF4 双侧的 `e1/e2` 独立生成。

Vortex [元素分层采样](https://github.com/vortexgpgpu/vortex/blob/d6e0c68bd/hw/unittest/tcu_fedp/fedp.py#L1043)和 [scale 生成](https://github.com/vortexgpgpu/vortex/blob/d6e0c68bd/hw/unittest/tcu_fedp/main.cpp#L511)提供了思路。数据由本项目生成并按本项目的格式和精度合同计算 golden。

## 生成和重放

从仓库根目录运行，先按 [CModel 构建说明](../../../src/cmodel/README.md)准备 CModel，并将 Verilator 加入 PATH。

```bash
python3 test/data/random_gen/generate.py \
  --out test/data/dp/random_gen/runs/h16q32e64-l29-dp39-v2

python3 test/data/random_gen/run_rtl.py \
  --dataset test/data/dp/random_gen/runs/h16q32e64-l29-dp39-v2
```

生成和重放是两条独立命令。套件根目录包含总索引 `manifest.json`，每种格式按 `<format>/K<logical_k>/random_10000/` 保存三份文件。BF16 对应 `bf16/K16/random_10000/`，与 `correct_961` 采用同样的文件组织。

- `inputs.txt` 采用 `DP_INPUTS_V1`，共 10,000 笔打包请求。第二行 `10000 16` 中的 16 是硬件 `K_FP16`。
- `expected.jsonl` 每笔一行，记录 `id`、`d_datatype`、`last`、输入分层、有限窗口 golden `d`、精确数学 golden `exact_fp32_or_int32` 和有限窗口丢位标记。
- `manifest.json` 保存逻辑 K、窗口宽度、每个种子的 ID 区间和分层配额，以及输入和期望的 SHA-256。套件总索引保存这 11 份格式清单的指纹、生成器及参考源码指纹。

两条命令均支持 `--workers`，重放入口也支持 `--verilator`。重放入口校验文件指纹，将每种格式的整份 `inputs.txt` 直接交给 testbench，逐笔读取已保存的 `expected.jsonl` 做比对，并以同一份请求和期望核对 CModel。每种格式在连续 10,000 拍的输入上检查结果位型、类型、`last`、L8 和 II=1。运行摘要位于 `test/runs/verilog/<run-id>/stratified-summary.json`。语料保存在本地，按生成命令可重建。

精确数学 golden 对已编码的输入做有理数点积、块缩放与加 C，浮点最终做一次 FP32 RNE，整数按 INT32 回绕。报告给出逐位一致率、有限 FP32 输出的 ULP 分布、非有限位型差异和分层输出类型。99% 是数学精度观测目标，功能通过以有限窗口 golden 为准。
