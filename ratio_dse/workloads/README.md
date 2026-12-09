# 工作负载职责

从模型 JSON 和 trace 计算 Prefill FLOPs 的实操见[多精度工作负载分析](workload-analysis.md)，含 Qwen3、DeepSeek-V4.1 示例和[类别 × 精度交叉表](workload-analysis-breakdown.csv)。

后续保存 GEMM 形状、batch、依赖、频次、数据布局、精度资格、输入来源及初始/最终存储状态。真实 trace 与量化/质量验证通过 ID/hash 关联。

单 GEMM、多 GEMM 集合、训练/推理阶段与端到端模型是不同评价范围，不能混称。大型张量和原始 trace 外部归档；配置、精简统计和引用元数据进入 Git。
