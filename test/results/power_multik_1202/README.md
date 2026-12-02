# 全系列 14 种 DP 配比 `dataset_power_multik_v1` Verilator 验证报告（2026-12-02）

- **测试目的**：对全部 14 种 DP 配比在统一多 K 功耗与结构压力数据集 `dataset_power_multik_v1`（每格式 2,048 笔：前 1,024 笔为 Qwen3-8B 真实 GEMM 功耗激励，后 1,024 笔为原生 K 结构与特殊值压力；异构配比自动对非活跃扩展槽注入 `0xFF` NaN 毒值）上进行 Verilator 全量验证，输出 `BitAcc (Hit@0ULP)` 与 `Hit@1ULP` 指标。
- **RTL 快照**：`DP_verilog_9b5d13ef410fddbf`（`LOCAL_W=27, GLOBAL_W=37`，Verilator 5.050，L8 / II=1）
- **中间产物目录**：`test/runs/dp_top_eval/power_multik_1202/<profile>/`
- **汇总 JSON**：[summary_all_14_profiles.json](summary_all_14_profiles.json)

## 14 种 DP 配比总览（vs 256-bit MPFR Golden）

| DP 配比 | 四元组 `(B,QE,Q,E)` | 测试格式数 | Power BitAcc 0ULP (Min / Avg) | Power Hit@1ULP (Min) | Normals Hit@1ULP (Min) | INT32 Exact | Special Pass | 分格式详表 |
| :--- | :--- | ---: | ---: | ---: | ---: | :---: | :---: | :--- |
| `t8h16q32e64` | `(4,0,0,0)` | 11 | 98.93% / 99.79% | 99.80% | 99.02% | True | True | [dp_top_t8h16q32e64.md](dp_top_t8h16q32e64.md) |
| `e64` | `(0,0,0,4)` | 3 | 100.00% / 100.00% | 100.00% | 99.80% | True | True | [dp_top_e64.md](dp_top_e64.md) |
| `q32e64` | `(0,4,0,0)` | 7 | 99.90% / 99.99% | 100.00% | 99.02% | True | True | [dp_top_q32e64.md](dp_top_q32e64.md) |
| `q64` | `(0,0,8,0)` | 4 | 99.90% / 99.95% | 100.00% | 99.41% | True | True | [dp_top_q64.md](dp_top_q64.md) |
| `t8h16q32e96` | `(4,0,0,2)` | 11 | 98.93% / 99.79% | 99.80% | 99.02% | True | True | [dp_top_t8h16q32e96.md](dp_top_t8h16q32e96.md) |
| `t8h16q32e128` | `(4,0,0,4)` | 11 | 98.93% / 99.79% | 99.80% | 99.02% | True | True | [dp_top_t8h16q32e128.md](dp_top_t8h16q32e128.md) |
| `t8h16q32e192` | `(4,0,0,8)` | 11 | 98.93% / 99.79% | 99.80% | 99.02% | True | True | [dp_top_t8h16q32e192.md](dp_top_t8h16q32e192.md) |
| `t8h16q32e256` | `(4,0,0,12)` | 11 | 98.93% / 99.79% | 99.80% | 99.02% | True | True | [dp_top_t8h16q32e256.md](dp_top_t8h16q32e256.md) |
| `t8h16q64e64` | `(4,0,4,0)` | 11 | 98.93% / 99.79% | 99.80% | 99.41% | True | True | [dp_top_t8h16q64e64.md](dp_top_t8h16q64e64.md) |
| `t8h16q96e64` | `(4,0,8,0)` | 11 | 98.93% / 99.77% | 99.80% | 99.22% | True | True | [dp_top_t8h16q96e64.md](dp_top_t8h16q96e64.md) |
| `t8h16q128e64` | `(4,0,12,0)` | 11 | 98.93% / 99.79% | 99.80% | 98.83% | True | True | [dp_top_t8h16q128e64.md](dp_top_t8h16q128e64.md) |
| `t8h16q64e128` | `(4,4,0,0)` | 11 | 98.93% / 99.79% | 99.80% | 99.41% | True | True | [dp_top_t8h16q64e128.md](dp_top_t8h16q64e128.md) |
| `t8h16q96e192` | `(4,8,0,0)` | 11 | 98.93% / 99.77% | 99.80% | 99.22% | True | True | [dp_top_t8h16q96e192.md](dp_top_t8h16q96e192.md) |
| `t8h16q128e256` | `(4,12,0,0)` | 11 | 98.93% / 99.79% | 99.80% | 98.83% | True | True | [dp_top_t8h16q128e256.md](dp_top_t8h16q128e256.md) |
