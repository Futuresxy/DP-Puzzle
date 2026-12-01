# `dp_top` 大规模二进制精度测试与位宽扫描框架 (`dp_top_eval`)

本框架专用于基线多精度 `dp_top`（`K_FP16=16`，支持 11 种精度）的大规模原始 `.bin` 精度测试、NVIDIA B200 同层级对标评估，以及 **S3 (`LOCAL_W`) × S6 (`GLOBAL_W`)** 移位位宽二维扫描。

其余混合配比顶层（`t8h16q32e96`、`t8h16q64e128_opt` 等）仍由原有的 `test/run_mixed_verilog.py` / `test/run_lowp_verilog.py` 承担小规模正确性与 DC/功耗门禁，两者完全解耦。

## 1. 目录与模块层次

```text
test/run_dp_top_eval.py          统一 CLI 入口 (list / run / sweep)
test/dp_top_eval/
├── README.md                    框架说明与测试流程
├── registry.py                  11 种 dp_top 格式注册表、RTL 参数边界校验、.bin 完整性检查
├── builder.py                   RTL 冻结快照 (hw/rtl/<export-id>/) + Verilator C++ 编译缓存
├── runner.py                    批量仿真、原始 dut_out.bin 落盘、调用 eval_accuracy.py 对标 B200
├── sweep.py                     S3 (LOCAL_W) x S6 (GLOBAL_W) 自动扫描与 CSV/JSON/MD 汇总
└── sim/
    ├── dp_top_packer.hpp        原始 .bin -> dp_top 硬件接口位打包与 scale 广播转换层
    ├── dp_top_eval_main.cpp     原生 Verilator C++ 驱动（直读/直写 .bin，II=1/L=8 协议检查）
    └── test_packer.cpp          打包转换层独立 C++ 单元测试
```

## 2. 原始 `.bin` 到 `dp_top` 接口转换规则

集中定义于 [dp_top_packer.hpp](sim/dp_top_packer.hpp)：

| 格式 | `dt` | `K` | 数据转换 (`in_a`/`in_b`, 256b) | Scale / 元数据转换 (`in_scale_*`, 32b = 4 groups) | `dut_out.bin` 类型 |
| --- | ---: | ---: | --- | --- | --- |
| `tf32` | `0` | 8 | `u32[8]` 直通，低 13b 清零 | `SC_NONE` (0) | `float32[N]` |
| `fp16` | `1` | 16 | `u16[16]` 小端直通 | `SC_NONE` (0) | `float32[N]` |
| `bf16` | `2` | 16 | `u16[16]` 小端直通 | `SC_NONE` (0) | `float32[N]` |
| `mxfp8_e4m3` | `3` | 32 | `u8[32]` 直通 | `SC_E8M0`：1B → `[s, s, s, s]` | `float32[N]` |
| `mxfp8_e5m2` | `4` | 32 | `u8[32]` 直通 | `SC_E8M0`：1B → `[s, s, s, s]` | `float32[N]` |
| `mxfp6_e3m2` | `5` | 32 | `u8_high6` 直通（低 2b 清零） | `SC_E8M0`：1B → `[s, s, s, s]` | `float32[N]` |
| `mxfp6_e2m3` | `6` | 32 | `u8_high6` 直通（低 2b 清零） | `SC_E8M0`：1B → `[s, s, s, s]` | `float32[N]` |
| `mxfp4_e2m1` | `7` | 64 | `u4x2[32]` 直通（偶元素低 4b） | `SC_E8M0`：2B → `[s0, s0, s1, s1]` | `float32[N]` |
| `nvfp4_e2m1` | `8` | 64 | `u4x2[32]` 直通 | `SC_E4M3`：4B → `[s0, s1, s2, s3]` | `float32[N]` |
| `hif4` | `9` | 64 | `u4x2[32]` 直通 | `SC_E6M2`：1B → `[s, s, s, s]`；`e1(u16)`/`e2(u8)` 直通 | `float32[N]` |
| `int8` | `10` | 32 | `i8[32]` 直通，`c_datatype=INT32` | `SC_NONE` (0) | `int32[N]` |
| `uint8` | — | — | `dp_top` 未实现无符号 INT8 | 自动跳过并在 `summary.json` 记录原因 | — |

## 3. 标准测试流程与命令

```bash
# 1. 查看支持格式与转换规则
python3 test/run_dp_top_eval.py list

# 2. 单点全量测试（默认 LOCAL_W=28, GLOBAL_W=40，自动产出 dut_out.bin + B200 对比报告）
python3 test/run_dp_top_eval.py run --local-w 28 --global-w 40

# 3. 仅跑指定格式 / 限制样本数（调试用）
python3 test/run_dp_top_eval.py run --formats bf16,mxfp6_e3m2,hif4 --max-cases 2000 --no-eval

# 4. S3 (LOCAL_W) x S6 (GLOBAL_W) 二维位宽扫描并对标 B200
python3 test/run_dp_top_eval.py sweep \
  --local-widths 27,28,29,30,32,36 \
  --global-widths 34,36,38,40,44,48,56 \
  --output-dir test/runs/dp_top_eval/sweep_s3_s6_v1

# 5. C++ 打包转换层单元测试
g++ -O2 -std=c++20 -Itest/dp_top_eval/sim test/dp_top_eval/sim/test_packer.cpp -o /tmp/test_packer && /tmp/test_packer
```

## 4. 输出文件规范

### 单点运行 (`run`)
```text
<output-dir>/
├── run_meta.json              RTL export_id、参数、Verilator 版本、数据集来源与命令
├── summary.json               全格式协议状态、耗时、SHA-256 与 B200 判定摘要
├── eval_vs_b200.md            统一 ULP 命中率标准（Hit@1ULP & Hit@4ULP）B200 对比表
├── eval_vs_b200.json          同上，完整结构化 JSON 指标
├── outputs/<fmt>/
│   ├── dut_out.bin            与 eval_accuracy.py 直接兼容的小端扁平二进制输出
│   └── run_info.json          本格式元数据与输入输出 SHA-256
└── logs/                      lint.log、compile.log、sim_<fmt>.log
```

### 二维扫描 (`sweep`)
```text
<output-dir>/
├── sweep_report.md            各 (LOCAL_W, GLOBAL_W) 点 vs B200 通过率与失败桶汇总表
├── sweep_summary.json         扫描配置、跳过非法点与各点摘要
├── sweep_matrix.csv           扁平 CSV（每行 = local_w, global_w, format, bucket + 全部精度指标）
└── points/L<L>_G<G>/          每个扫描点的完整单点输出目录
```
