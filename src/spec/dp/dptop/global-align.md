> 功能：全局比较指数与一次对齐移位及延迟反码；范围：dp_top v2.0（默认 36-bit 移位、单向 C 右移、延迟 `+1` 反码）；三个混合顶层与 Q32E64 保留 v1.9 兼容参数，E64 保留旧实现；版本：v2.0；修改时间：2026-12-02 01:38:00 +08:00；对应代码：[dp_global_align.v](../../../verilog/top/common/dp_global_align.v)、[dp_bidir_shift.v](../../../verilog/arithmetic/dp_bidir_shift.v)、[dp_rtz_shift.v](../../../verilog/arithmetic/dp_rtz_shift.v)。

# 全局比较指数与一次对齐移位

S5 group 输出原幅值 `m`、`msb_exp`（原 `A_raw`）、`norm_exp`（`compare_exp = msb_exp - clz(m)`）、符号与分类；C 直接输出 24-bit 有效尾数与 `compare_exp = c_anchor`，不做 LZD，非正规 C 保留 `0.xxx` 及 `c_anchor = -126`，零与特殊源不参与 MAX。

S6 计算 `E_max = max(active compare_exp)`，默认幅值窗口 `GLOBAL_MAG_W = 36`（`GLOBAL_W = 37`）：
- **Groups `0..GROUPS-1`**：按 `net = msb_exp - E_max` 走单次 `dp_bidir_shift`（正左移消耗前导零，负右移 RTZ）；
- **C 通道（Source `N-1`，`PRECOMPUTED_EXPONENT=1`）**：因 `c_z = 0` 恒满足 `E_max >= c_anchor`，直接特化为单向 `dp_rtz_shift #(.W(36), .IN_W(24))`，移位量 `E_max - c_anchor`；
- **延迟 `+1` 反码（`DELAYED_NEGATE=1`）**：移位后负源仅做 1 级 XOR 按位取反，通过 `out_cin_sum` 将 `+1` 计数延迟至 S7 CSA 吸收，彻底移除 `N` 路 37-bit 串行补码器；INT8 模式下 Group 走反码 `+1`，INT32 C 直接以补码静态落位（`neg_cin[C] = 0`）。

比较指数不假设 MAX 源首位必为 1，S8 仍按最终和重新 LZD、单向归一化与 RNE。完整合同与验证见 [dp_top v2.0 规范](dp-top-v2.0.md#62-stage-6-全局对齐c-单向右移与延迟-1-反码)。
