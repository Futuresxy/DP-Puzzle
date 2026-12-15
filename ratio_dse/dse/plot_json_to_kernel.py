"""绘制 PPT 讲解图：统一模型 JSON 模板 -> 参数化 GEMM 算子表 -> 多精度计算量转换。"""
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
from matplotlib import font_manager as fm


def _setup_fonts():
    for path in (
        '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
        '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc',
        '/usr/share/fonts/Alibaba-PuHuiTi-Regular.otf',
    ):
        if Path(path).exists():
            fm.fontManager.addfont(path)
    noto_name = fm.FontProperties(
        fname='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
    ).get_name()
    plt.rcParams['font.family'] = 'sans-serif'
    plt.rcParams['font.sans-serif'] = [noto_name, 'Alibaba PuHuiTi', 'DejaVu Sans']
    plt.rcParams['font.monospace'] = [noto_name, 'DejaVu Sans Mono']
    plt.rcParams['mathtext.fontset'] = 'dejavusans'
    plt.rcParams['axes.unicode_minus'] = False


def _box(ax, x, y, w, h, fc='#FFFFFF', ec='#CBD5E1', lw=1.3, radius=0.14, zorder=2):
    patch = FancyBboxPatch(
        (x, y), w, h,
        boxstyle=f'round,pad=0.0,rounding_size={radius}',
        facecolor=fc, edgecolor=ec, linewidth=lw, zorder=zorder,
    )
    ax.add_patch(patch)
    return patch


def _arrow(ax, x1, y1, x2, y2, color='#334155', lw=2.0, rad=0.0, zorder=5):
    arr = FancyArrowPatch(
        (x1, y1), (x2, y2),
        arrowstyle='-|>,head_length=8,head_width=5',
        connectionstyle=f'arc3,rad={rad}',
        color=color, linewidth=lw, zorder=zorder,
    )
    ax.add_patch(arr)


def build_diagram(out_dir: Path):
    _setup_fonts()
    fig, ax = plt.subplots(figsize=(16.0, 8.2), dpi=300)
    ax.set_xlim(0, 16.0)
    ax.set_ylim(0, 8.2)
    ax.axis('off')
    fig.patch.set_facecolor('#FFFFFF')

    # ── Palette ─────────────────────────────────────────────────────────────
    NAVY = '#0F172A'
    SLATE = '#334155'
    MUTED = '#64748B'

    AMBER_FG, AMBER_BG, AMBER_BD = '#B45309', '#FFFBEB', '#F59E0B'
    BLUE_FG, BLUE_BG, BLUE_BD = '#1D4ED8', '#EFF6FF', '#3B82F6'
    GREEN_FG, GREEN_BG, GREEN_BD = '#047857', '#ECFDF5', '#10B981'
    PURPLE_FG, PURPLE_BG, PURPLE_BD = '#6D28D9', '#F5F3FF', '#8B5CF6'
    GRAY_FG, GRAY_BG, GRAY_BD = '#475569', '#F8FAFC', '#94A3B8'

    # ── Top Concept Banner (centered, comfortable padding) ──────────────────
    _box(ax, 0.25, 7.45, 15.50, 0.56, fc='#F1F5F9', ec='#CBD5E1', lw=1.1, radius=0.10)
    ax.text(
        8.00, 7.73,
        '核心抽象（动静分离）：模型 JSON 静态确定权重维度 (N, K)、repeat 与精度标签；'
        '真实 Trace 仅动态注入序列长度 M = S，即可自动展开并汇总多精度 FLOPs',
        fontsize=10.8, fontweight='bold', color=NAVY, va='center', ha='center', zorder=4,
    )

    # ========================================================================
    # ZONE 1 (LEFT): Unified Model JSON + Dynamic Trace Input
    # ========================================================================
    lx, lw_box = 0.25, 4.55

    # Main JSON card
    _box(ax, lx, 2.02, lw_box, 5.20, fc='#FFFFFF', ec='#94A3B8', lw=1.4, radius=0.14)
    # Header bar
    _box(ax, lx, 6.68, lw_box, 0.54, fc='#1E293B', ec='#1E293B', lw=1.0, radius=0.12, zorder=3)
    ax.add_patch(plt.Rectangle((lx, 6.68), lw_box, 0.16, fc='#1E293B', ec='none', zorder=3))
    ax.text(lx + 0.18, 6.95, '① 统一模型 JSON 描述', fontsize=11.8, fontweight='bold',
            color='#FFFFFF', va='center', ha='left', zorder=4)
    _box(ax, lx + 2.98, 6.78, 1.40, 0.34, fc='#334155', ec='#64748B', lw=0.8, radius=0.08, zorder=4)
    ax.text(lx + 3.68, 6.95, 'Qwen3-32B 示例', fontsize=9.0, fontweight='bold',
            color='#E2E8F0', va='center', ha='center', zorder=5)

    # 1a. Base geometry
    _box(ax, lx + 0.14, 5.66, lw_box - 0.28, 0.88, fc='#F8FAFC', ec='#E2E8F0', lw=0.9, radius=0.08, zorder=3)
    ax.add_patch(plt.Rectangle((lx + 0.14, 5.66), 0.08, 0.88, fc='#475569', ec='none', zorder=4))
    base_lines = [
        ('"num_layers": 64', r'$L$ (层数)'),
        ('"hidden_size": 5120', r'$H$ (隐藏维)'),
        ('"max_context": 40960', r'$S_{\max}$ (上下文上限)'),
    ]
    for idx, (code, note) in enumerate(base_lines):
        yy = 6.36 - idx * 0.26
        ax.text(lx + 0.30, yy, code, fontsize=8.9, color=NAVY, va='center', zorder=4)
        ax.text(lx + 2.75, yy, f'// {note}', fontsize=8.3, color=MUTED, va='center', zorder=4)

    # 1b. Attention block
    _box(ax, lx + 0.14, 4.34, lw_box - 0.28, 1.20, fc=BLUE_BG, ec='#BFDBFE', lw=0.9, radius=0.08, zorder=3)
    ax.add_patch(plt.Rectangle((lx + 0.14, 4.34), 0.08, 1.20, fc=BLUE_BD, ec='none', zorder=4))
    ax.text(lx + 0.30, 5.36, '"attn": {  // MHA | GQA | MQA | MLA',
            fontsize=8.7, fontweight='bold', color=BLUE_FG, va='center', zorder=4)
    ax.text(lx + 0.30, 5.08, '  "type": "gqa",   "causal": true,',
            fontsize=8.6, color=NAVY, va='center', zorder=4)
    ax.text(lx + 0.30, 4.81, '  "num_heads": 64, "num_kv_heads": 8,',
            fontsize=8.6, color=NAVY, va='center', zorder=4)
    ax.text(lx + 3.68, 4.81, r'$n_q, n_{kv}$', fontsize=8.8, fontweight='bold', color=BLUE_FG, va='center', zorder=4)
    ax.text(lx + 0.30, 4.53, '  "head_dim": 128   // MLA增补低秩维 }',
            fontsize=8.5, color=NAVY, va='center', zorder=4)
    ax.text(lx + 3.92, 4.53, r'$d_h$', fontsize=8.8, fontweight='bold', color=BLUE_FG, va='center', zorder=4)

    # 1c. FFN / MoE block
    _box(ax, lx + 0.14, 3.12, lw_box - 0.28, 1.10, fc=GREEN_BG, ec='#A7F3D0', lw=0.9, radius=0.08, zorder=3)
    ax.add_patch(plt.Rectangle((lx + 0.14, 3.12), 0.08, 1.10, fc=GREEN_BD, ec='none', zorder=4))
    ax.text(lx + 0.30, 4.04, '"ffn": {  // 2-Layer | SwiGLU | MoE',
            fontsize=8.7, fontweight='bold', color=GREEN_FG, va='center', zorder=4)
    ax.text(lx + 0.30, 3.76, '  "type": "swiglu",',
            fontsize=8.6, color=NAVY, va='center', zorder=4)
    ax.text(lx + 0.30, 3.50, '  "intermediate_size": 25600',
            fontsize=8.6, color=NAVY, va='center', zorder=4)
    ax.text(lx + 3.65, 3.50, r'$D_{ff}$', fontsize=8.9, fontweight='bold', color=GREEN_FG, va='center', zorder=4)
    ax.text(lx + 0.30, 3.26, r'  // MoE 增补: active_experts ($E_{\mathrm{act}}$), shared }',
            fontsize=7.9, color=GREEN_FG, va='center', zorder=4)

    # 1d. Precisions block
    _box(ax, lx + 0.14, 2.16, lw_box - 0.28, 0.84, fc=AMBER_BG, ec='#FDE68A', lw=0.9, radius=0.08, zorder=3)
    ax.add_patch(plt.Rectangle((lx + 0.14, 2.16), 0.08, 0.84, fc=AMBER_BD, ec='none', zorder=4))
    ax.text(lx + 0.30, 2.83, '"precisions": {  // 对齐官方/量化配置',
            fontsize=8.7, fontweight='bold', color=AMBER_FG, va='center', zorder=4)
    ax.text(lx + 0.30, 2.56, '  "attn_proj": "BF16/FP8",  "attn_core": "BF16/FP8",',
            fontsize=8.0, color=NAVY, va='center', zorder=4)
    ax.text(lx + 0.30, 2.31, '  "ffn": "BF16/FP8/FP4",    "lm_head": "BF16"  }',
            fontsize=8.0, color=NAVY, va='center', zorder=4)

    # Dynamic Trace Card (bottom-left, comfortable margins)
    _box(ax, lx, 0.30, lw_box, 1.48, fc=PURPLE_BG, ec=PURPLE_BD, lw=1.4, radius=0.14)
    ax.text(lx + 0.18, 1.50, '② 真实请求 Trace（动态输入）', fontsize=11.2, fontweight='bold',
            color=PURPLE_FG, va='center', ha='left', zorder=4)
    ax.text(lx + 0.18, 1.15, r'• 读取真实 Prefill 长度集合 $\{S_1, S_2, \dots, S_m\}$',
            fontsize=9.0, color=NAVY, va='center', ha='left', zorder=4)
    ax.text(lx + 0.18, 0.83, r'• 按模型上下文上限过滤合法请求：$S_i \leq S_{\max}$',
            fontsize=9.0, color=NAVY, va='center', ha='left', zorder=4)
    ax.text(lx + 0.18, 0.50, r'• 动态注入 GEMM 行维度：$M = S_i$',
            fontsize=9.3, fontweight='bold', color=PURPLE_FG, va='center', ha='left', zorder=4)

    # ========================================================================
    # ZONE 2 (CENTER): Parameterized Unrolling Engine
    # ========================================================================
    cx, cw = 5.20, 1.32
    _box(ax, cx, 2.25, cw, 3.70, fc='#F8FAFC', ec='#334155', lw=1.6, radius=0.16, zorder=3)
    ax.text(cx + cw / 2, 5.55, '参数化\n算子展开', fontsize=11.8, fontweight='bold',
            color=NAVY, va='center', ha='center', linespacing=1.25, zorder=4)
    ax.plot([cx + 0.16, cx + cw - 0.16], [5.05, 5.05], color='#CBD5E1', lw=1.0, zorder=4)

    _box(ax, cx + 0.11, 3.82, cw - 0.22, 1.08, fc='#EFF6FF', ec='#93C5FD', lw=1.0, radius=0.10, zorder=4)
    ax.text(cx + cw / 2, 4.66, '静态确定', fontsize=9.6, fontweight='bold', color=BLUE_FG, ha='center', va='center', zorder=5)
    ax.text(cx + cw / 2, 4.20, '形状 (N, K)\nRepeat 次数\nRole & 精度', fontsize=8.5, color=NAVY,
            ha='center', va='center', linespacing=1.32, zorder=5)

    ax.text(cx + cw / 2, 3.57, '+', fontsize=14, fontweight='bold', color=SLATE, ha='center', va='center', zorder=5)

    _box(ax, cx + 0.11, 2.42, cw - 0.22, 0.92, fc=PURPLE_BG, ec='#C4B5FD', lw=1.0, radius=0.10, zorder=4)
    ax.text(cx + cw / 2, 3.09, '动态注入', fontsize=9.6, fontweight='bold', color=PURPLE_FG, ha='center', va='center', zorder=5)
    ax.text(cx + cw / 2, 2.68, r'$M = S_i$' + '\n(合法长度)', fontsize=8.6, color=NAVY,
            ha='center', va='center', linespacing=1.28, zorder=5)

    # Arrows: Left -> Center -> Right (clean connections)
    _arrow(ax, lx + lw_box + 0.03, 4.45, cx - 0.04, 4.40, color='#334155', lw=2.2)
    _arrow(ax, lx + lw_box + 0.03, 1.04, cx - 0.04, 2.86, color=PURPLE_FG, lw=2.2, rad=0.20)
    _arrow(ax, cx + cw + 0.03, 4.25, 6.88, 4.25, color='#0F172A', lw=2.4)

    # ========================================================================
    # ZONE 3 (RIGHT): Standardized GEMM Kernel Table + Precision Aggregation
    # ========================================================================
    rx, rw = 6.92, 8.83
    _box(ax, rx, 2.12, rw, 5.10, fc='#FFFFFF', ec='#94A3B8', lw=1.4, radius=0.14)
    # Header
    _box(ax, rx, 6.68, rw, 0.54, fc='#1E293B', ec='#1E293B', lw=1.0, radius=0.12, zorder=3)
    ax.add_patch(plt.Rectangle((rx, 6.68), rw, 0.16, fc='#1E293B', ec='none', zorder=3))
    ax.text(rx + 0.20, 6.95, '③ 标准化 GEMM 算子表征与 FLOPs 转换', fontsize=11.8, fontweight='bold',
            color='#FFFFFF', va='center', ha='left', zorder=4)
    ax.text(rx + rw - 0.20, 6.95, r'统一公式：$\mathrm{FLOPs} = 2 \cdot M \cdot N \cdot K \cdot \mathrm{repeat}$',
            fontsize=9.6, fontweight='bold', color='#FDE68A', va='center', ha='right', zorder=4)

    # Column x positions (generous spacing, zero collision)
    col_x = [
        rx + 0.26,  # Kernel / Role
        rx + 2.02,  # (M, N, K)
        rx + 3.86,  # Repeat
        rx + 4.82,  # FLOPs
        rx + 7.26,  # Qwen3-32B example
    ]
    col_titles = [
        '算子 Kernel / 类别',
        'GEMM 形状 (M, N, K)',
        'Repeat',
        '计算量 FLOPs 表征',
        'Qwen3-32B 示例',
    ]
    _box(ax, rx + 0.12, 6.20, rw - 0.24, 0.36, fc='#F1F5F9', ec='#CBD5E1', lw=0.8, radius=0.06, zorder=3)
    for cx_col, title in zip(col_x, col_titles):
        ax.text(cx_col, 6.38, title, fontsize=9.1, fontweight='bold', color=NAVY,
                va='center', ha='left', zorder=4)

    rows = [
        {
            'bg': AMBER_BG, 'bd': AMBER_BD, 'fg': AMBER_FG,
            'kernel': 'q_proj / o_proj\n[Attn Proj]',
            'shape': r'$(S,\ n_q d_h,\ H)$' + '\n' + r'$(S,\ H,\ n_q d_h)$',
            'rep': r'$L$',
            'flops': r'$2 \cdot S \cdot (n_q d_h) \cdot H \cdot L$' + '\n各 1 次  [线性 $O(S)$]',
            'ex': '(8192, 5120)\n× 64 层',
        },
        {
            'bg': AMBER_BG, 'bd': AMBER_BD, 'fg': AMBER_FG,
            'kernel': 'k_proj / v_proj\n[Attn Proj · GQA]',
            'shape': r'$(S,\ n_{kv} d_h,\ H)$' + '\nMHA/GQA/MQA 统一',
            'rep': r'$L$',
            'flops': r'$2 \cdot S \cdot (n_{kv} d_h) \cdot H \cdot L$' + '\n各 1 次  [线性 $O(S)$]',
            'ex': '(1024, 5120)\n× 64 层',
        },
        {
            'bg': BLUE_BG, 'bd': BLUE_BD, 'fg': BLUE_FG,
            'kernel': 'attn.qk / attn.pv\n[Attn Core · 因果]',
            'shape': r'QK: $(S,\ S,\ d_h)$' + '\n' + r'PV: $(S,\ d_h,\ S)$',
            'rep': r'$L \cdot n_q$',
            'flops': r'$2 \cdot \frac{S(S+1)}{2} \cdot d_h \cdot (L n_q)$' + '\nQK/PV 各 1 次  [二次 $O(S^2)$]',
            'ex': r'$d_h = 128$' + '\n× 4096 头·层',
            'bold_flops': True,
        },
        {
            'bg': GREEN_BG, 'bd': GREEN_BD, 'fg': GREEN_FG,
            'kernel': 'mlp / moe\n[gate, up, down]',
            'shape': r'$(S,\ D_{ff},\ H)\ \times 2$' + '\n' + r'$(S,\ H,\ D_{ff})\ \times 1$',
            'rep': r'$L\ (\cdot E_{\mathrm{act}})$',
            'flops': r'$3 \times 2 \cdot S \cdot D_{ff} \cdot H \cdot L E_{\mathrm{act}}$' + '\n(2-Layer 无 gate 为 2×) [$O(S)$]',
            'ex': r'$D_{ff} = 25600$' + '\n× 64 层',
        },
        {
            'bg': GRAY_BG, 'bd': GRAY_BD, 'fg': GRAY_FG,
            'kernel': 'lm_head\n[输出词表投影]',
            'shape': r'$(1,\ V,\ H)$' + '\nPrefill 仅算末位',
            'rep': r'$1$',
            'flops': r'$2 \cdot 1 \cdot V \cdot H$' + '\n[常数 $O(1)$]',
            'ex': '(151936, 5120)\n× 1 (M=1)',
        },
    ]

    row_h = 0.67
    row_gap = 0.085
    start_y = 5.45
    for i, r in enumerate(rows):
        ry = start_y - i * (row_h + row_gap)
        _box(ax, rx + 0.12, ry, rw - 0.24, row_h, fc=r['bg'], ec=r['bd'], lw=1.0, radius=0.07, zorder=3)
        ax.add_patch(plt.Rectangle((rx + 0.12, ry), 0.08, row_h, fc=r['bd'], ec='none', zorder=4))

        mid_y = ry + row_h / 2
        ax.text(col_x[0], mid_y, r['kernel'], fontsize=8.7, fontweight='bold',
                color=r['fg'], va='center', ha='left', linespacing=1.30, zorder=4)
        ax.text(col_x[1], mid_y, r['shape'], fontsize=8.4, color=NAVY,
                va='center', ha='left', linespacing=1.34, zorder=4)
        ax.text(col_x[2], mid_y, r['rep'], fontsize=9.0, fontweight='bold', color=NAVY,
                va='center', ha='left', zorder=4)
        ax.text(col_x[3], mid_y, r['flops'], fontsize=8.3,
                fontweight='bold' if r.get('bold_flops') else 'normal',
                color=r['fg'] if r.get('bold_flops') else NAVY,
                va='center', ha='left', linespacing=1.34, zorder=4)
        ax.text(col_x[4], mid_y, r['ex'], fontsize=8.3, color=SLATE,
                va='center', ha='left', linespacing=1.34, zorder=4)

    # Footnote inside right card
    ax.text(
        rx + 0.18, 2.27,
        r'注：MLA 将 Q/KV 投影替换为低秩压缩 GEMM；MoE 按单 Token 激活专家数 $E_{\mathrm{act}}$ 扩展 repeat（共享专家另计）。',
        fontsize=8.1, color=MUTED, va='center', ha='left', zorder=4,
    )

    # Downward Arrow to Precision Aggregation Output
    _arrow(ax, rx + rw / 2, 2.09, rx + rw / 2, 1.62, color='#0F172A', lw=2.2)
    ax.text(rx + rw / 2 + 0.18, 1.86, r'按各算子精度标签 $p \in \{\mathrm{BF16},\ \mathrm{FP8},\ \mathrm{FP4}\}$ 累加汇总',
            fontsize=9.0, fontweight='bold', color=SLATE, va='center', ha='left', zorder=5)

    # Bottom-Right Output Card: Precision-Aggregated Workload Vector
    _box(ax, rx, 0.30, rw, 1.28, fc='#F8FAFC', ec='#0F172A', lw=1.5, radius=0.14, zorder=3)
    ax.text(rx + 0.22, 1.28, '④ 输出：多精度计算负载向量', fontsize=11.2, fontweight='bold',
            color=NAVY, va='center', ha='left', zorder=4)
    ax.text(
        rx + 0.22, 0.74,
        r'$W_p = \mathrm{Mean}_{S_i \leq S_{\max}}\!\left[\ \sum_{\mathrm{prec}(k)=p} \mathrm{FLOPs}_k(S_i)\ \right]$',
        fontsize=10.5, color=NAVY, va='center', ha='left', zorder=4,
    )

    # Three precision pill badges
    pills = [
        (r'$W_{\mathrm{BF16}}$', '#1E3A8A', '#DBEAFE', '#3B82F6'),
        (r'$W_{\mathrm{FP8}}$',  '#92400E', '#FEF3C7', '#F59E0B'),
        (r'$W_{\mathrm{FP4}}$',  '#065F46', '#D1FAE5', '#10B981'),
    ]
    px0 = rx + 5.18
    for idx, (label, fg, bg, bd) in enumerate(pills):
        px = px0 + idx * 1.16
        _box(ax, px, 0.72, 1.04, 0.62, fc=bg, ec=bd, lw=1.3, radius=0.10, zorder=4)
        ax.text(px + 0.52, 1.03, label, fontsize=11.0, fontweight='bold',
                color=fg, ha='center', va='center', zorder=5)

    ax.text(rx + 6.92, 0.48, '→ 送入芯片有效算力模型评估加速比',
            fontsize=8.8, fontweight='bold', color=BLUE_FG, ha='center', va='center', zorder=4)

    out_dir.mkdir(parents=True, exist_ok=True)
    png_path = out_dir / 'workload_json_to_kernel_ppt.png'
    pdf_path = out_dir / 'workload_json_to_kernel_ppt.pdf'
    fig.savefig(png_path, dpi=300, bbox_inches='tight', pad_inches=0.12, facecolor='#FFFFFF')
    fig.savefig(pdf_path, bbox_inches='tight', pad_inches=0.12, facecolor='#FFFFFF')
    plt.close(fig)
    print(f'Saved: {png_path}\nSaved: {pdf_path}')


if __name__ == '__main__':
    build_diagram(Path('paper/assets'))
