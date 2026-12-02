# `src/verilog/top/common/` 顶层共用模块

全部算力配比顶层均已统一收敛至单一参数化核心 [dp_top.v](../dp_top.v)，本目录仅保留共用全局对齐模块：

| 模块 | 职责 | 调用方 |
| --- | --- | --- |
| [dp_global_align.v](dp_global_align.v) | 支持逐源参与屏蔽（`in_source_active`）的 `E_max` 选择、组双向移位、C 单向 24-bit 右移与延迟 `+1` 反码 | `dp_top`（所有配比共用） |

> 历史 `dp_top_mixed.v`、`dp_top_lowp.v`、`dp_mixed_global_align.v` 已随 v2.1 统一参数化顶层重构退役删除，完整历史保留于 Git 记录。
