# 标准数据集规范与 DC / 门级仿真(GLS) / SAIF 功耗对接说明

本仓库的数据资产统一存放于 `test/testdata_arch/`，按用途明确划分为两套标准二进制数据集，**不再维护历史 `test/data/` 文本/JSONL 旧格式**。

---

## 1. 两套数据集的明确定位

| 数据集 | 路径 | 规模 | 定位与使用场景 |
|---|---|---|---|
| **`dataset_v1`** | `test/testdata_arch/{data,golden,ref_b200}/dataset_v1/` | 11 格式 × 26.5k~29.5k（共 308,500 笔，固定 4-group） | **历史定标与 B200 对齐基准**：已完成 `LOCAL_W=27, GLOBAL_W=37` 位宽选型并证明与 NVIDIA B200 精度齐平；日常开发无需反复重跑，仅在改动数值位宽/舍入算法时复核 |
| **`dataset_power_multik_v1`** | `test/testdata_arch/{data,golden}/dataset_power_multik_v1/<fmt>/K<xx>/` | 35 份 `<fmt>/K<xx>` × 2,048 笔 | **日常主力数据集（一鱼两吃）**：<br>• **`0..1023`（1,024 笔）**：同源 Qwen3-8B `K=256` 真实 GEMM 切片 → **唯一统一功耗测试激励**<br>• **`1024..2047`（1,024 笔）**：原生大 K 结构/特殊值边界 → **日常多配比功能回归** |

---

## 2. `dataset_power_multik_v1` 目录与数据构成

### 2.1 目录层级（第一层：数据类型；第二层：并行度 `Kxx`）

```text
test/testdata_arch/data/dataset_power_multik_v1/
├── manifest.json
├── tf32/        K8/
├── fp16/        K16/
├── bf16/        K16/
├── int8/        K32/
├── mxfp8_e4m3/  K32/  K64/  K96/  K128/
├── mxfp8_e5m2/  K32/  K64/  K96/  K128/
├── mxfp6_e3m2/  K32/  K64/  K96/  K128/
├── mxfp6_e2m3/  K32/  K64/  K96/  K128/
├── mxfp4_e2m1/  K64/  K96/  K128/ K192/ K256/
├── nvfp4_e2m1/  K64/  K96/  K128/ K192/ K256/
└── hif4/        K64/  K96/  K128/ K192/ K256/

test/testdata_arch/golden/dataset_power_multik_v1/
└── （与 data 完全镜像的 <fmt>/K<xx>/，含 256-bit MPFR 精确参考）
```

### 2.2 样本分段（每份 2,048 笔）

| 索引范围 | 数量 | `category_id` | 内容与目的 |
|---|---:|---|---|
| **`0 .. 1023`** | **1,024** | `5` (`real_qwen3_8b`) | **统一功耗主集**：从 Qwen3-8B 真实 BF16 前向（0..5 层，`L1_down_proj`、`L1_gate_proj`、`L5_q_proj`、`L5_o_proj`、`L5_down_proj` 均匀采样并打散）提取的 `K=256` 母池前缀 `[:, :K]`，经统一 [formats.py](file:///home/songxy/workspace/DP-Puzzel/test/testdata_arch/scripts/formats.py) 量化得到（含真实前序部分和 `C_fp32`） |
| `1024 .. 1279` | 256 | `3` (`normals`) | **单组逐个隔离扫描**（`g = 0 .. G-1`）：仅第 `g` 组非零，其余组为 `-0.0 × +0.0`，验证每个扩展 group 的数据/scale/`HIF4_SLOT` 接线 |
| `1280 .. 1535` | 256 | `3` (`normals`) | **全组满载混合符号随机**：所有 `G` 组同时非零，验证 `8/10/14/18`-输入 `dp_final_csa_sum` 与 `out_cin_sum` |
| `1536 .. 1663` | 128 | `6` (`cancel`) | **跨组精确抵消**：低半区与高半区异号大数抵消 + 小残差 `C` |
| `1664 .. 1791` | 128 | `8` (`wide_scale`) / `7` (`swamping`) | **高位组 `E_max` 主导 / 宽 scale 差** |
| `1792 .. 1855` | 64 | `0` (`zeros`) | **全组 `±0` 与全负零 `-0.0`**（严格比特级验证所有 `N` 源 `&negative_zero`） |
| `1856 .. 1919` | 64 | `1` (`infinities`) | **高位组 `±Inf` 与 `+Inf + -Inf -> NaN`**（无 Inf 格式测 `C=±Inf` 及溢出） |
| `1920 .. 1983` | 64 | `2` (`nans`) | **高位组 payload NaN 与 scale NaN（`0xFF` / `0x7F`）** |
| `1984 .. 2047` | 64 | `4` (`subnormals`) | **全组次正规数 / 最小幅值** |

### 2.3 二进制 `.bin` 文件布局（支持任意 `G = 1..16` group）

每个 `<fmt>/K<xx>/` 目录均满足统一的小端（Little-Endian）紧密打包规律（每 group 固定 **8 bytes = 64 bits**）：

| 文件名 | 每笔字节数 | 编码规则 |
|---|---:|---|
| `a_data.bin` / `b_data.bin` | `8 * G` | `tf32`=`u32`(低13b清零)；`fp16/bf16`=`u16`；`mxfp8`=`u8`；`mxfp6`=`u8_high6`(`code<<2`)；`mxfp4/nvfp4/hif4`=`u4x2`(偶低奇高)；`int8`=`i8` |
| `c_init.bin` | `4` | `fp32`（浮点模式）或 `int32`（`int8` 模式） |
| `a_scale.bin` / `b_scale.bin` | `ceil(G / gpb)` | `nvfp4`: `gpb=1` (E4M3)；`mxfp4`: `gpb=2` (UE8M0)；`mxfp8/6`: `gpb=4` (UE8M0)；`hif4`: `gpb=4` (E6M2) |
| `a_e1.bin` / `b_e1.bin` | `G / 2` | 仅 `hif4`：每 group 4 bit，小端按位紧密打包（bit `j` 对应第 `j` 个 4-elem 子块） |
| `a_e2.bin` / `b_e2.bin` | `ceil(G / 4)` | 仅 `hif4`：每 group 2 bit，小端按位紧密打包（bit `j` 对应第 `j` 个 8-elem 子块） |
| `category_id.bin` | `1` | 类别 ID（`0..8`，`5 = real_qwen3_8b`） |
| `meta.json` | — | 该目录的 `format / k / groups / payload_bytes / scale_bytes / e1_bytes / e2_bytes` 元数据 |

> **重建命令**（若将来需扩展新 `K` 或换模型池）：
> ```bash
> python3 test/testdata_arch/scripts/gen_power_multik_dataset.py
> test/testdata_arch/scripts/golden_mpfr \
>   --data-root test/testdata_arch/data/dataset_power_multik_v1 \
>   --golden-root test/testdata_arch/golden/dataset_power_multik_v1
> ```

---

## 3. 后续 DC 综合与门级仿真（GLS → SAIF → Power Compiler）对接规范

为了保证后续 **N12 DC 综合 + VCS 门级仿真 SAIF + Power Compiler 功耗分析** 流程极简且跨配比绝对公平，明确如下统一接口约定：

1. **RTL 单一来源（DC 与仿真共用）**：
   - DC 综合直接消费 `test/dp_top_eval/snapshot.py` 冻结的 `hw/rtl/DP_verilog_<16位hash>/` 快照，通过对应薄壳 wrapper（如 `dp_top_t8h16q32e256`、`dp_top_q64` 等）或参数特化综合出综合后网表（`.v` + `.ddc` + `.sdc`）。
   - 门禁前置：综合前须已通过 `python3 test/run_dp_top_eval.py run --profile <profile> --power-multik`（同时保存了 `outputs/<fmt>/dut_out.bin` 作为精确 RTL 参考）。

2. **门级仿真（VCS GLS）激励与 SAIF 采样窗口**：
   - **唯一输入源**：`test/testdata_arch/data/dataset_power_multik_v1/<fmt>/K<native_K>/` 的**前 1,024 笔**（索引 `0..1023`，即纯 Qwen3-8B 真实切片，不含 `1024..2047` 人工特殊值）。
   - **GLS 数据馈入方式**：在 `hw/power/` 中通过极薄的 `.bin -> VCS hex/mem` 导出脚本（或 VCS DPI-C 直接复用 `dp_top_eval` 的二进制解包逻辑）将前 1,024 笔送入综合网表，**不再单独维护另一套 `inputs.jsonl` 功耗数据**。
   - **GLS 正确性双校验**：VCS 门级仿真必须将 1,024 笔门级输出 `out_d` 与同快照、同输入下 Verilator 产出的 `dut_out.bin[0..1023]` 做 **100% 逐比特比对**（确认零 X/Z、零综合等价性偏差），比对通过才允许采信该 SAIF。
   - **SAIF 翻转窗口**：在复位释放、流水线填满（8 拍）进入稳态 `II=1` 后开启 `$set_toggle_region` / `$toggle_start`，覆盖完整有效计算窗口（如 `512 ns` 或 `1,024 ns` @ 1 GHz），再 `$toggle_stop` / `$toggle_report` 导出原生 SAIF 给 Power Compiler。

3. **功耗测试时的非参与端口约定（重要区别）**：
   - **功能验证（Verilator）**：在异构配比跑非扩展模式时主动启用 `--poison-inactive`（向空闲扩展端口灌 `0xFF`），以验证 `in_source_active` 屏蔽正确性。
   - **功耗仿真（VCS GLS）**：空闲扩展端口应**保持静态 `0`（不灌毒、不翻转）**，真实反映系统侧关闭/静默空闲端口时的门控低功耗表现，避免人工翻转污染动态功耗读数。
