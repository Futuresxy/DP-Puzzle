# DP Unified Verilator 测试框架说明

本文档定义当前统一参数化 `dp_top`（v2.0+，`LOCAL_W=27, GLOBAL_W=37`）的标准功能验证框架。整个 `test/` 目录已收口为**单一自包含框架**（无外部历史依赖），覆盖任意合法 `(NUM_BASE_GROUPS, NUM_QE_GROUPS, NUM_Q_GROUPS, NUM_E_GROUPS)` 算力配比（`1..16` group）。

---

## 1. 目录职责

```text
test/
├── README.md                    # 总览与一键常用命令
├── run_dp_top_eval.py           # 唯一 CLI 入口：list / run / sweep
├── doc/
│   ├── framework.md             # 本文档：Verilator 测试框架、协议与扩展规范
│   └── datasets-and-power-gls.md# 标准数据集规范、二进制布局与 DC/GLS/SAIF 功耗对接
├── dp_top_eval/                 # 核心评测引擎（自包含）
│   ├── snapshot.py              # 内容寻址 RTL 冻结（hw/rtl/DP_verilog_<16位hash>/）
│   ├── builder.py               # Verilator --lint-only + --cc --exe --build 编译缓存
│   ├── registry.py              # 11 格式编码表、配比注册表、原生 K 自动推导
│   ├── runner.py                # 仿真调度、非参与端口自动灌毒、SHA-256 落盘
│   ├── metrics.py               # B200 对标（dataset_v1）+ MPFR 原生多 K 评分
│   ├── sweep.py                 # S3(LOCAL_W) × S6(GLOBAL_W) 位宽扫描
│   └── sim/
│       ├── dp_top_eval_main.cpp # 通用 1..16 group 高速 Verilator C++ 驱动
│       └── dp_top_packer.hpp    # 格式常量与 4-group 兼容编码辅助
├── testdata_arch/               # 唯一标准数据与参考中心（见 datasets-and-power-gls.md）
├── results/                     # 历史与里程碑验证报告留档
└── runs/dp_top_eval/            # 运行输出与编译缓存（可随时清理重建）
```

---

## 2. Verilator 端到端测试流程

```text
src/verilog/files.f (统一参数化 dp_top.v + Base/QE/Q/E 全部子模块)
      │
      ▼  Step 1: RTL 冻结 (snapshot.py)
hw/rtl/DP_verilog_<fingerprint[:16]>/
      │  • 逐文件计算 SHA-256，生成 manifest.json 与 files.f
      │  • 仿真、DC 综合、门级仿真(GLS)与功耗分析共用同一份冻结快照
      ▼  Step 2: Verilator Lint & C++ 编译 (builder.py)
verilator --lint-only -Wall -Wno-UNUSEDSIGNAL -Wno-DECLFILENAME
verilator --cc --exe --build -O3
      │  • 编译期特化参数：-GNUM_BASE_GROUPS / -GNUM_QE_GROUPS / -GNUM_Q_GROUPS / -GNUM_E_GROUPS
      │  • 位宽参数：-GLOCAL_W=27 -GGLOBAL_W=37
      │  • 宏传递端口宽度：-DDP_TOTAL_GROUPS=<G> -DDP_HIF4_GROUPS=<H>
      │  • 链接 C++ 测试台：sim/dp_top_eval_main.cpp
      │  • 缓存路径：test/runs/dp_top_eval/_build/<export_id>_b<B>_qe<QE>_q<Q>_e<E>_i<I>_l<L>_g<G>_<harness_hash>/
      ▼  Step 3: 高速二进制流仿真 (runner.py -> Vdp_top)
      │  • 按配比自动选择原生并行度目录 <fmt>/K<native_K>/
      │  • C++ 驱动通过 C++20 `if constexpr` 统一兼容标量与任意宽度 `VlWide<N>`
      │  • II=1 满拍流式输入，每拍严格检查：
      │      1. 原子三源握手：out_a_ready == out_b_ready == out_c_ready == drive_valid
      │      2. 固定 8 拍延迟：out_valid、out_last、out_d_datatype 精确匹配 L=8 移位队列
      │      3. 异构屏蔽灌毒：当 native_groups < TOTAL_GROUPS 时自动启用 `--poison-inactive`，
      │         在非参与扩展槽位注入 0xFF（NaN payload + NaN scale + 全 1 HiF4 元数据）
      │  • 原始 32-bit 结果直接落盘为 outputs/<fmt>/dut_out.bin（并计算 SHA-256）
      ▼  Step 4: 自动评分 (metrics.py)
      ├── dataset_power_multik_v1 -> evaluate_vs_mpfr_multik() -> eval_vs_mpfr.{md,json}
      └── dataset_v1              -> compare_vs_b200()         -> eval_vs_b200.{md,json}
```

---

## 3. 常用命令速查

### 日常原生多 K 功能验收（推荐，全部 9 配比 ~3 秒）
```bash
# 全部 9 种主配比（自动匹配原生 K + 自动灌毒 + MPFR 256-bit 评分）
python3 test/run_dp_top_eval.py run --profile all-profiles --power-multik

# 单个内置配比（如 t8h16q32e256 / t8h16q128e256 / q64 / e64）
python3 test/run_dp_top_eval.py run --profile t8h16q128e256 --power-multik

# 任意自定义配比（无需改代码）
python3 test/run_dp_top_eval.py run --profile custom \
  --base-groups 4 --qe-groups 0 --q-groups 0 --e-groups 8 --power-multik
```

### B200 基准全量定标（308,500 笔，仅在调整数值位宽/舍入算法时运行）
```bash
python3 test/run_dp_top_eval.py run --profile t8h16q32e64 --local-w 27 --global-w 37
```

### 查看支持格式与配比
```bash
python3 test/run_dp_top_eval.py list
```

---

## 4. 新增算力配比的标准做法

框架设计为**配置驱动**，新增一个算力配比时只需：
1. 在 [registry.py](file:///home/songxy/workspace/DP-Puzzel/test/dp_top_eval/registry.py) 的 `RATIO_PROFILES` 中登记 `(Base, QE, Q, E)` 四元组（或直接命令行 `--profile custom --base-groups ...`）；
2. 若新配比引入了现有集合 `{Q: 32/64/96/128, E: 64/96/128/192/256}` 之外的并行度 `K`，只需在 `gen_power_multik_dataset.py` 的 `DATASET_SPECS` 中追加对应 `K` 并重跑 `gen_power_multik_dataset.py` + `golden_mpfr`（总计 < 5 秒）；
3. 无需修改 C++ harness、评分器或调度代码。
