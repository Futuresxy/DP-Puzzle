# `dp_top` S3 (`LOCAL_W`) × S6 (`GLOBAL_W`) 扫描汇总（统一 ULP 命中率标准）

- 全部 6 个数值桶统一通过标准：`DUT Hit@1ULP >= B200 - 0.1%` 且 `DUT Hit@4ULP >= B200 - 0.1%`

| `LOCAL_W` (S3) | `GLOBAL_W` (S6) | B200-Tier Pass | 最小余量 `min Δ1ULP` (最紧桶) | Failed Buckets |
| ---: | ---: | ---: | :--- | :--- |
| 27 | 31 | 80/83 | `-0.53%` (`mxfp4_e2m1/subnormals`) | mxfp4_e2m1/infinities, mxfp4_e2m1/subnormals, mxfp4_e2m1/wide_scale |
| 27 | 32 | 81/83 | `-0.37%` (`mxfp4_e2m1/subnormals`) | mxfp4_e2m1/infinities, mxfp4_e2m1/subnormals |
| 27 | 33 | 81/83 | `-0.27%` (`mxfp4_e2m1/subnormals`) | mxfp4_e2m1/infinities, mxfp4_e2m1/subnormals |
| 27 | 34 | 81/83 | `-0.20%` (`mxfp4_e2m1/subnormals`) | mxfp4_e2m1/infinities, mxfp4_e2m1/subnormals |
| 27 | 35 | 82/83 | `-0.03%` (`mxfp4_e2m1/wide_scale`) | mxfp4_e2m1/infinities |
| 27 | 36 | 82/83 | `-0.03%` (`mxfp4_e2m1/wide_scale`) | mxfp4_e2m1/infinities |
| 27 | 37 | 82/83 | `+0.00%` (`mxfp6_e3m2/real_qwen3_8b`) | mxfp4_e2m1/infinities |
| 27 | 38 | 82/83 | `+0.00%` (`mxfp6_e3m2/real_qwen3_8b`) | mxfp4_e2m1/infinities |
| 27 | 40 | 82/83 | `+0.00%` (`mxfp6_e3m2/real_qwen3_8b`) | mxfp4_e2m1/infinities |
| 27 | 42 | 83/83 | `+0.00%` (`mxfp6_e3m2/real_qwen3_8b`) | **NONE (ALL PASS)** |
