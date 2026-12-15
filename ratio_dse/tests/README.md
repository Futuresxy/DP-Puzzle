# 检查

在仓库根目录运行 `python3 -m unittest discover -s ratio_dse/tests -v`。测试覆盖重复层的逻辑形状、因果有效配对、MoE 路由、上下文边界、精度映射、K 补齐、预算限核、完整场景覆盖和吞吐损失。测试数据写到临时目录。

出图可用 `python3 ratio_dse/dse/run.py --plot --output /tmp/ratio_dse_check` 检查。解析计算的回归通过只能说明代码遵循这些公式，芯片级性能仍需独立校准。
