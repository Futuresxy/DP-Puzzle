# Experiment 1: S3 (`LOCAL_W`) Sweep for Non-FP4 Formats

| Group | `LOCAL_W` (S3) | `GLOBAL_W` (S6) | S6 Shifter | CSA `SUM_W` | Pass | `min ΔHit@1ULP` (Worst Bucket) | Failed |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- | :--- |
| `zero_pad` | 25 | 29 | 28 | 32 | 51/65 | `-5.17%` (`fp16/subnormals`) | tf32/normals, fp16/normals, fp16/subnormals, fp16/real_qwen3_8b, fp16/swamping, bf16/normals, bf16/real_qwen3_8b, bf16/swamping, mxfp8_e4m3/normals, mxfp8_e4m3/wide_scale, mxfp8_e5m2/normals, mxfp8_e5m2/subnormals, mxfp8_e5m2/swamping, mxfp8_e5m2/wide_scale |
| `zero_pad` | 26 | 30 | 29 | 33 | 59/65 | `-1.23%` (`fp16/subnormals`) | fp16/subnormals, mxfp8_e4m3/normals, mxfp8_e4m3/wide_scale, mxfp8_e5m2/normals, mxfp8_e5m2/subnormals, mxfp8_e5m2/wide_scale |
| `zero_pad` | 27 | 31 | 30 | 34 | 65/65 | `+0.00%` (`mxfp6_e3m2/real_qwen3_8b`) | **ALL PASS** |
| `zero_pad` | 28 | 32 | 31 | 35 | 65/65 | `+0.00%` (`mxfp6_e3m2/real_qwen3_8b`) | **ALL PASS** |
| `zero_pad` | 29 | 33 | 32 | 36 | 65/65 | `+0.00%` (`mxfp6_e3m2/real_qwen3_8b`) | **ALL PASS** |
| `zero_pad` | 30 | 34 | 33 | 37 | 65/65 | `+0.00%` (`mxfp6_e3m2/real_qwen3_8b`) | **ALL PASS** |
| `control_G38` | 25 | 38 | 37 | 41 | 51/65 | `-5.23%` (`fp16/subnormals`) | tf32/normals, fp16/normals, fp16/subnormals, fp16/real_qwen3_8b, fp16/swamping, bf16/normals, bf16/real_qwen3_8b, bf16/swamping, mxfp8_e4m3/normals, mxfp8_e4m3/wide_scale, mxfp8_e5m2/normals, mxfp8_e5m2/subnormals, mxfp8_e5m2/swamping, mxfp8_e5m2/wide_scale |
| `control_G38` | 26 | 38 | 37 | 41 | 60/65 | `-1.20%` (`fp16/subnormals`) | fp16/subnormals, mxfp8_e4m3/normals, mxfp8_e4m3/wide_scale, mxfp8_e5m2/normals, mxfp8_e5m2/subnormals |
| `control_G38` | 27 | 38 | 37 | 41 | 65/65 | `+0.00%` (`mxfp6_e3m2/real_qwen3_8b`) | **ALL PASS** |
| `control_G38` | 28 | 38 | 37 | 41 | 65/65 | `+0.00%` (`mxfp6_e3m2/real_qwen3_8b`) | **ALL PASS** |
| `control_G38` | 29 | 38 | 37 | 41 | 65/65 | `+0.00%` (`mxfp6_e3m2/real_qwen3_8b`) | **ALL PASS** |
| `control_G38` | 30 | 38 | 37 | 41 | 65/65 | `+0.00%` (`mxfp6_e3m2/real_qwen3_8b`) | **ALL PASS** |
