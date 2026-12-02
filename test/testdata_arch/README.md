# DP Accuracy Test Data & Reference Architecture (`testdata_arch`)

本目录包含面向多精度点积单元（DP-Puzzel）的**统一测试数据集**、**1024-bit MPFR 数学 Golden**、**NVIDIA B200 原生 Tensor Core 参考结果**，以及**解耦的精度评价与位宽扫描脚本**。

## 1. 目录结构

```text
testdata_arch/
├── data/
│   ├── qwen3_8b_raw/             # 从本地 Qwen3-8B (BF16) 真实 Prefill 抓取的 10,000 组 K=64 GEMM 切片
│   └── dataset_v1/               # 固化后的 12 种格式二进制测试集 (共 331,000 条点积)
│       ├── manifest.json         # 全量元数据 (格式、K、条数、存储类型、分类统计)
│       └── <fmt>/                # tf32, fp16, bf16, mxfp8_e4m3, mxfp8_e5m2, mxfp6_e3m2, mxfp6_e2m3,
│                                 # mxfp4_e2m1, nvfp4_e2m1, hif4, int8, uint8
├── golden/                       # dataset_v1 和 dataset_power_multik_v1 的数学真值
├── ref_b200/dataset_v1/<fmt>/    # NVIDIA B200 (sm_100a) 原生 Tensor Core 实测输出 + SASS 校验
├── reports/                      # 精度对比报表 (Markdown / JSON)
└── scripts/
    ├── extract_qwen3_gemm.py     # Qwen3-8B BF16 真实激活与权重切片抓取
    ├── formats.py                # 12 种格式 bit 级编解码器与量化器
    ├── gen_dataset.py            # 测试数据集生成器
    ├── golden_mpfr.cpp           # C++20 + GNU MPFR 1024-bit 精确累加 Golden
    ├── eval_accuracy.py          # 解耦的精度评价与 DUT vs B200 同层级判定工具
    └── export_txt.py             # 导出可读十六进制 .txt 辅助脚本 (用于 RTL Debug)
```

## 2. 二进制数据存放规范（供 RTL / CModel Testbench 直接读取）

所有文件均为**小端序（Little-Endian）原始扁平二进制**，按样本索引 `i = 0 .. N-1` 连续排列：

| 格式 | 原生 $K$ | `a_data.bin` / `b_data.bin` | `c_init.bin` | Scale / Metadata 文件 | Golden 输出文件 | B200 参考文件 |
| :--- | ---: | :--- | :--- | :--- | :--- | :--- |
| `tf32` | 8 | `uint32[N, 8]`（FP32 低 13b 为 0） | `float32[N]` | 无 | `golden_fp64.bin`, `golden_rne_fp32.bin`, `golden_abs_sum_fp64.bin` | `b200_out.bin` (`float32[N]`) |
| `fp16` | 16 | `uint16[N, 16]`（IEEE binary16） | `float32[N]` | 无 | 同上 | `b200_out.bin` |
| `bf16` | 16 | `uint16[N, 16]`（bfloat16） | `float32[N]` | 无 | 同上 | `b200_out.bin` |
| `mxfp8_e4m3` | 32 | `uint8[N, 32]`（E4M3, `0x7F/0xFF`=NaN） | `float32[N]` | `a_scale.bin`/`b_scale.bin`: `uint8[N, 1]`（UE8M0） | 同上 | `b200_out.bin` |
| `mxfp8_e5m2` | 32 | `uint8[N, 32]`（E5M2） | `float32[N]` | `a_scale.bin`/`b_scale.bin`: `uint8[N, 1]`（UE8M0） | 同上 | `b200_out.bin` |
| `mxfp6_e3m2` | 32 | `uint8[N, 32]`（**高 6b 有效 `[7:2]`，低 2b 补 0**） | `float32[N]` | `a_scale.bin`/`b_scale.bin`: `uint8[N, 1]`（UE8M0） | 同上 | `b200_out.bin` |
| `mxfp6_e2m3` | 32 | `uint8[N, 32]`（**高 6b 有效 `[7:2]`，低 2b 补 0**） | `float32[N]` | `a_scale.bin`/`b_scale.bin`: `uint8[N, 1]`（UE8M0） | 同上 | `b200_out.bin` |
| `mxfp4_e2m1` | 64 | `uint8[N, 32]`（2 elems/byte: 偶低 4b, 奇高 4b） | `float32[N]` | `a_scale.bin`/`b_scale.bin`: `uint8[N, 2]`（UE8M0, block=32） | 同上 | `b200_out.bin` |
| `nvfp4_e2m1` | 64 | `uint8[N, 32]`（2 elems/byte: 偶低 4b, 奇高 4b） | `float32[N]` | `a_scale.bin`/`b_scale.bin`: `uint8[N, 4]`（非负 E4M3, block=16, 无全局 scale） | 同上 | `b200_out.bin` |
| `hif4` | 64 | `uint8[N, 32]`（2 elems/byte: S1P2 偶低 4b, 奇高 4b） | `float32[N]` | `a_scale.bin`/`b_scale.bin`: `uint8[N, 1]`（无符号 E6M2, bias=48, `0xFF`=NaN）；`a_e1.bin`/`b_e1.bin`: `uint16[N]`（16b）；`a_e2.bin`/`b_e2.bin`: `uint8[N]`（8b） | 同上 | 无（仅 Golden vs Ours） |
| `int8` | 32 | `int8[N, 32]` | `int32[N]` | 无 | `golden_int32.bin` | `b200_out.bin` (`int32[N]`) |
| `uint8` | 32 | `uint8[N, 32]` | `int32[N]` | 无 | `golden_int32.bin` | `b200_out.bin` (`int32[N]`) |

每种格式额外附带 `category_id.bin`（`uint8[N]`）：
`0=zeros`, `1=infinities`, `2=nans`, `3=normals`, `4=subnormals`, `5=real_qwen3_8b`, `6=cancel`, `7=swamping`, `8=wide_scale`。

### 数学 Golden 的重生与验收

从仓库根目录运行以下命令。生成器在累加发生中间舍入时退出并报告格式、样本和项索引。浮点输出由精确累加结果直接按 RNE 舍入。位宽推导见[数学参考模型](test_arch_detail/test_arch_detail.md#3-高精度数学基准模型mpfr-golden设计)。

```bash
g++ -O3 -std=c++20 test/testdata_arch/scripts/golden_mpfr.cpp -lmpfr -lgmp -o /tmp/dp_golden_mpfr
for dataset in dataset_v1 dataset_power_multik_v1; do
  /tmp/dp_golden_mpfr \
    --data-root "test/testdata_arch/data/$dataset" \
    --golden-root "test/testdata_arch/golden/$dataset"
done
```

两套数据共 402,680 笔，1024-bit 输出已与独立任意精度整数复算逐笔核对，NaN 按类别比较。本次重生修正了旧数据中的 7 笔 FP32 数值与 2 笔 TF32 零符号。旧位宽扫描报告记录当时的 256-bit 结果。

## 3. 对接自研 RTL / CModel 进行位宽扫描与比对

1. 让你的 CModel 或 RTL Testbench 读取 `data/dataset_v1/<fmt>/` 中的输入文件，将计算结果以相同顺序保存为 `<my_dut_dir>/<fmt>/dut_out.bin`（浮点格式为 `float32[N]`，定点格式为 `int32[N]`）。
2. 一键运行精度对比与同层级判定：
```bash
python3 scripts/eval_accuracy.py \
  --dut-dir /path/to/my_dut_out \
  --dut-name dp_w26 \
  --out-md reports/dp_w26_vs_b200.md \
  --out-json reports/dp_w26_vs_b200.json
```
3. 如需针对单条失败用例在 RTL 中单步 Debug，可导出十六进制文本：
```bash
python3 scripts/export_txt.py --fmt hif4 --start 0 --count 20 --out /tmp/hif4_debug.txt
```
