# 时序约束职责

后续按已确认接口维护时钟、IO 延迟、输入转换、输出负载、复位和必要时序例外。所有值来自设计/PVT要求，不用示例 1 ns 代替真实目标；变更随综合 run 保存配置快照。

当前不保存生成 SDC；显式 JSON 约束由 `../templates/DC.tcl` 应用，并在每份 run 的 `netlist/<Top>.sdc` 导出。参考预算在 `../constraints/reference-1410mhz.json`，无默认启用的目标工况。v1 为单时钟/统一 IO，min/max 独立，不包含时序例外；新增例外先更新契约和验收，不能编辑 run 快照。

clock_gating 默认开启，hierarchy 默认保留所有模块和 PE 子树。展开按 expand_depth、expand_modules、expand_instances 选择，keep_modules 优先。面积比较时同时核对门控、hold、层级及 IO 策略。

`dp-mixed-1000mhz-incremental.json` 对混合顶层和当前多精度基线使用同一1ns/IO/clock-gating/N12 Vt预算。关闭显式面积恢复；初次compile_ultra后若setup仍为负，最多进行两次受支持的incremental优化，不retime。仅展开dp_lib_DFF*/dp_dff_*寄存器包装，保留lane/group/算术层级，便于门控共享及短路径缓冲。源RTL仍显式使用DFF，不改变L8。旧配置省略timing_incremental_passes时默认为0。X-2025.06明确忽略timing_high_effort_script，流程不请求该过时选项，报告门禁仍拒绝被忽略的设置。

`dp-{1200,1300,1410}mhz-incremental.json` 沿用 1.10 GHz 的输入输出、时钟门控和物理规则，调整目标周期。`dp-{1200,1250,1300,1410}mhz-combinational-expand.json` 同时展开指定的组合模块，允许 DC 跨模块优化规约、缩放和舍入，保留 lane、group 和乘法器边界。1.20 GHz 配置另外展开指数 bank 和加法树。具体路径、时序与面积见 [频率实测](../records/dp_top_q32e64_n12_frequency_20261204.md)。
