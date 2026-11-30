# 同配比 DP 原生 K 对照

测量已完成，见 [四档 N12 综合](../dc_syn/records/native_k_20261115.md) 和 [四档同源负载功耗](../power/records/native_k_20261115.md)。下文保留测量前的验证状态、激励构造及原始比较假设。

目标是分离原生点积长度与精度配比的影响。四档都使用多精度 Group、H:Q:E=1:2:4、LOCAL28/GLOBAL40、L8/II=1。H16 的对照值来自已保留的 [N12 真实负载测量](../power/records/v19_six_architectures_20261110.md)，采用 N12 TT、0.7 V、85°C、1 GHz、ICG 开启及综合后零延迟门级功耗。新增三档功能验证、DC 输入检查和功耗数据 RTL 重放均通过。DC 原版 X-2025.06 启动报 `Fatal: Design Compiler is not enabled. (DCSH-1)`，在进入综合脚本前终止。新档面积、时序及功耗待许可恢复后完成。[功能回执](../../test/results/native-k-20261115.md) · [数量表 CSV](dp_native_k_20261115.csv) · [含来源 JSON](dp_native_k_20261115.json)

| 配置 | Group | BF16 / MXFP8 / MXFP4 MAC/cycle | 面积 µm² | BF16 / MXFP8 / MXFP4 总 mW | BF16 / MXFP8 / MXFP4 pJ/MAC |
| --- | ---: | --- | ---: | --- | --- |
| T2H4Q8E16 | 1 | 4 / 8 / 16 | 待测 | 待测 | 待测 |
| T4H8Q16E32 | 2 | 8 / 16 / 32 | 待测 | 待测 | 待测 |
| T8H16Q32E64 | 4 | 16 / 32 / 64 | 16165.122154 | 15.3283 / 16.0020 / 11.1965 | 0.9580 / 0.5001 / 0.1749 |
| T16H32Q64E128 | 8 | 32 / 64 / 128 | 待测 | 待测 | 待测 |

## H4、H8 的功耗数据如何构造

基线为同一 Qwen3-8B 第 0 层 MLP down-projection 的 1,024 个 `(token, output channel, k_start)` 样本。对应 BF16、MXFP8 E4M3、MXFP4 E2M1 分别从既有原生 K16、K32、K64 的编码向量切出前缀：

| 设计档 | BF16 A/B 元素范围 | MXFP8 A/B 元素范围 | MXFP4 A/B 元素范围 |
| --- | --- | --- | --- |
| H4 | [0, 4) | [0, 8) | [0, 16) |
| H8 | [0, 8) | [0, 16) | [0, 32) |
| H16 | [0, 16) | [0, 32) | [0, 64) |
| H32 | [0, 32) | [0, 64) | [0, 128) |

前缀保留逐位编码及所覆盖组的原尺度。MX 的外部量化块仍是 32 个元素，H4/H8 读取该块对应的尺度，即使单次 DP 只覆盖块的一部分。每笔沿用原样本基于 BF16 GEMM 前缀的 FP32 C，ID、顺序和 K 起点一致。每档重算 `D = dot(A_prefix,B_prefix)+C` 的有限窗口和数学参考，使用自身 A/B 端口宽度和满载 MAC 数。这个对照隔离了硬件 K 的影响，适用于比较每 MAC 功耗。不同档每笔的有效计算量不同，累积完整 GEMM 的分块、反馈和复用属于后续系统分析。

H32 的 BF16 前 32 元素直接取固定 SHA-256 的原 Qwen 样本档案。逐笔核对前 16 元素和 C 与基线一致。MXFP8 K64、MXFP4 K128 取仓库中已有同源输入，校验其前缀和尺度与基线逐笔一致。12 个 RTL 重放点每点先初始化，再连续发射 1,024 笔。VCS 功耗计划沿用第 256 至 767 笔对应的稳态 512 ns 窗口。

## 尺寸选择的判断依据

设组数为 G，单组对应某精度 k 个 MAC。DP 面积可分解为 `G × A_group + A_align(G+1) + A_reduce(G+1) + A_output(G)`。C 解包和输出通路的固定部分只需一份。S6 的 MAX、对齐和寄存，S7 压缩器以及结果位宽随 G 增长。H16 的综合层级报告中，四个多精度 Group 合计约 13,963 µm²，占 86.4%。单份全局对齐约占 7.0%，最终规约约占 1.0%，FP32 输出模块约占 2.2%。所以扩大 K 有摊薄固定成本的机制，仍需要实测增量面积验证，特别是 S6 扇出与移位和 S7 的归约关键路径。

在 1 GHz、II=1 且充分利用时，单档的峰值面效为 `2 × K × f / A`，每 MAC 能量为 `P/(K × f)`。H32 相比 H16 要同时提高面效和能效，要求面积小于 32,330.2443 µm²，且同格式功耗分别小于 30.6565 / 32.0040 / 22.3931 mW。H8 若想超过 H16，则相应指标要低于一半，H4 要低于四分之一。这些数值是盈亏分界，由已测基线推得。

K 变大也会提高单事务供数宽度。仅计 A/B payload，四档每周期输入需要 16、32、64、128 字节，未计尺度和 C/D。阵列应折算共享输入与广播复用后的实际带宽。若只看 K 尾块，`u_K = K_gemm / (ceil(K_gemm/K_native) × K_native)`。H32 的 E128 处理 K96 时 u_K=75%，H16 的 E64 同样要两个块且也是 75%，H8 的 E32 则整除。与此同时 E128 的完整块数更少，C/D 更新次数和归约请求也更少。在等面积比较中，应使用 `u × K × f /(II × A)`，再纳入可部署 DP 数、供数和 C 依赖，判断谁有实际优势。较大的 DP 将算力集中到更少的输出位置，可能不如小 DP 分配资源处理更多独立 M/N 输出灵活。

推荐实验分别对比持续满载的峰值效率和真实 GEMM 形状下的有效效率，并记录 S6/S7 面积和 slack、各模式动态/静态功耗，以及 C/D 数据量和 K 尾块损失。这样可以定位大 K 的收益来自固定后端摊销、跨请求开销下降，还是仅来自测试的满载条件。

## 复跑入口

在可取得 Synopsys 正式许可的环境中，用 H16 原综合的 `dp-mixed-1000mhz-incremental.json` 和通过输入预检的 export ID 执行 [DC check/prepare/run](../dc_syn/README.md)。每份 DC run 必须通过 setup、hold、电气规则和 VT 检查。独立诊断结果应保留不同 run ID。

```bash
# Python 3.11、Verilator 5.030，以及支持 C++20 coroutine 的编译器
python3.11 test/run_native_k_verilog.py --profile multi_k4 --verilator "$verilator"
# multi_k8、multi_k32 分别执行。基线的原完整回归使用 test/run_verilog.py。

# 生成对应档的三格式数据及 CModel 冻结档案，命令中的路径取实际输入
python3.11 hw/power/scripts/prepare_native_k_plan.py \
  --profile multi_k32 --directory "$experiment_dir" --samples "$qwen_samples"

# 数据已就绪且 DC 完整通过后，绑定显式 DC run
python3.11 hw/power/scripts/prepare_native_k_plan.py \
  --profile multi_k32 --directory "$experiment_dir" --dc-run "$dc_run"
python3.11 hw/power/scripts/run_power.py \
  --plan "$experiment_dir/plan.json" --machine "$licensed_power_machine" \
  --run-id "$power_run_id"
python3.11 hw/power/scripts/report_native_k.py \
  --campaign "hw/power/runs/$power_run_id" --output "$comparison_output"
```

H4/H8 生成数据时无需 `--samples`。同一报告可逐个传入多个已完成的 `--campaign`，报告会重验逐笔重放、库与工况、原生 K 以及审计产物哈希。对照中的 H16 既有测量可作为保留参考，也可传入同工况的 H16 重测。
