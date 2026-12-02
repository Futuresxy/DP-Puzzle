# `dp_top` 基础版 vs NVIDIA B200 精度验证报告（2026-12-02）

- **测试目的**：在 `dataset_v1`（308,500 笔用例，覆盖 11 种支持格式 × 9 类数值/特殊值桶）上，以 256-bit MPFR 为真值基准，横向对比 `dp_top` 基础版（`T8H16Q32E64`, `(4,0,0,0)`）与 NVIDIA B200 Tensor Core 精度。
- **RTL 快照**：`DP_verilog_9b5d13ef410fddbf`（`LOCAL_W=27, GLOBAL_W=37`，Verilator 5.050，L8 / II=1）
- **中间产物目录**：`test/runs/dp_top_eval/precisionB200_1202/t8h16q32e64/`
- **详细逐桶报告**：[dp_top_t8h16q32e64_vs_b200.md](dp_top_t8h16q32e64_vs_b200.md) | [dp_top_t8h16q32e64_vs_b200.json](dp_top_t8h16q32e64_vs_b200.json)

## 1. 总体结论

- **B200 对比总计**：`82/83` 个对比桶通过（`HiF4` 9 个桶为 `NO_B200_REF`，直接对 MPFR 达标）；
- **全部数值桶最小裕量**：`min_ΔHit@1ULP = +0.00%`（最紧桶 `mxfp6_e3m2/real_qwen3_8b`），**所有 6 类数值桶（`real_qwen3_8b / normals / subnormals / cancel / swamping / wide_scale`）100% 追平或优于 B200**；
- **唯一差异说明（`mxfp4_e2m1/infinities`: `498/500 = 99.60%` vs B200 `500/500`）**：2 笔极端抵消用例（case 982 / 995）中，Group 2/3 产生 `±6.9e+54`（指数 `+182`）并完全抵消为 0，而 Group 0/1 为 `±1.5e+43`（指数 `+143`，比 `E_max` 低 39 bit，超出 `GLOBAL_W=37` 的 36-bit 幅值窗口发生 RTZ 截断），属于有限累加窗口的预期数学边界行为，非电路缺陷。

## 2. 分格式核心指标汇总（`real_qwen3_8b` 与 `normals`）

| Format | Qwen3-8B BitAcc (0ULP) | Qwen3-8B Hit@1ULP | B200 Qwen3-8B Hit@1ULP | Normals Hit@1ULP | Status |
| :--- | ---: | ---: | ---: | ---: | :--- |
| `tf32` | 99.78% | 99.98% | 99.85% | 99.65% | **PASS** |
| `fp16` | 98.99% | 99.88% | 99.08% | 98.05% | **PASS** |
| `bf16` | 98.94% | 99.88% | 99.07% | 99.54% | **PASS** |
| `mxfp8_e4m3` | 99.93% | 99.98% | 99.96% | 98.58% | **PASS** |
| `mxfp8_e5m2` | 99.96% | 100.00% | 99.99% | 97.50% | **PASS** |
| `mxfp6_e3m2` | 100.00% | 100.00% | 100.00% | 100.00% | **PASS** |
| `mxfp6_e2m3` | 100.00% | 100.00% | 100.00% | 100.00% | **PASS** |
| `mxfp4_e2m1` | 100.00% | 100.00% | 100.00% | 99.98% | **NOTE (1 bucket)** |
| `nvfp4_e2m1` | 100.00% | 100.00% | 100.00% | 100.00% | **PASS** |
| `hif4` | 100.00% | 100.00% | NO_B200_REF | 100.00% | **PASS** |
| `int8` | INT32 (`mm=0`) | 100.00% | 100.00% | 100.00% | **PASS** |
