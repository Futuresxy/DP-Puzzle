#!/usr/bin/env python3
"""Generate DAC 2027 IEEEtran 10-pt dual-panel S3/S6 shift-width sweep figure."""
from pathlib import Path
import sys
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
LAB_DIR = Path(__file__).resolve().parents[1]
EXP1_DIR = LAB_DIR / "exp1_s3_non_fp4"
EXP2_DIR = LAB_DIR / "exp2_s6_fp4"
FIG_DIR = LAB_DIR / "figures" / "out"
FIG_DIR.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(ROOT / "dp-puzzle_dac2027/scripts"))
import figure_style  # noqa: E402

figure_style.configure(FIG_DIR.parent / ".mplcache")
import matplotlib.pyplot as plt  # noqa: E402


def main():
    df1 = pd.read_csv(EXP1_DIR / "sweep_matrix.csv")
    df2 = pd.read_csv(EXP2_DIR / "sweep_matrix.csv")

    # Stage 1: Non-FP4 float formats under minimal Stage-6 (zero-pad G = L + 4)
    df1_num = df1[(df1["group"] == "zero_pad") & (df1["kind"] == "numeric")].copy()
    s1 = df1_num.groupby("local_w")["delta_hit_1ulp"].min().sort_index() * 100.0
    x1 = s1.index.tolist()
    y1 = s1.values.tolist()

    # Stage 2: MXFP4 / NVFP4 numeric buckets at fixed Stage-3 = 27-bit
    df2_fp4 = df2[
        (df2["format"].isin(["mxfp4_e2m1", "nvfp4_e2m1"])) & (df2["kind"] == "numeric")
    ].copy()
    s2 = df2_fp4.groupby("global_w")["delta_hit_1ulp"].min().sort_index() * 100.0
    x2 = [int(gw) - 1 for gw in s2.index.tolist()]  # Stage-6 bidirectional shifter width
    y2 = s2.values.tolist()

    fig_w = figure_style.TEXT_WIDTH
    fig_h = 2.60
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(fig_w, fig_h))

    c_line = "#1f4e79"
    c_base = "#2e7d32"
    c_sel = "#c62828"

    # ---- Panel (a): Stage-3 Shifter Width (Non-FP4 Float Formats) ----
    ax1.axhline(0.0, color=c_base, linestyle="--", linewidth=1.1, label="B200 Baseline")
    ax1.plot(
        x1, y1, "o-", color=c_line, linewidth=1.6, markersize=4.8,
        label="Non-FP4 Float Formats", zorder=3,
    )
    ax1.axvline(27, color=c_sel, linestyle=":", linewidth=1.0, alpha=0.85, zorder=2)
    ax1.plot(
        [27], [s1.loc[27]], marker="o", markersize=8.5,
        markerfacecolor="none", markeredgecolor=c_sel, markeredgewidth=1.4, zorder=4,
    )
    ax1.annotate(
        r"27\,bit",
        xy=(27, s1.loc[27]),
        xytext=(27.35, -1.35),
        arrowprops=dict(arrowstyle="->", color=c_sel, lw=0.95),
        color=c_sel,
        fontsize=9.5,
    )
    ax1.set_title("(a)", pad=5)
    ax1.set_xlabel("Stage-3 Shifter Width (bit)")
    ax1.set_ylabel(r"Worst-Bucket $\Delta\mathrm{Hit@1ULP}$ (\%)")
    ax1.set_xticks(x1)
    ax1.set_ylim(-6.0, 0.75)
    ax1.grid(True, linestyle=":", linewidth=0.45, alpha=0.55)
    ax1.legend(loc="lower right", frameon=True, framealpha=0.92, edgecolor="#cccccc")

    # ---- Panel (b): Stage-6 Shifter Width (MXFP4 / NVFP4 Formats) ----
    ax2.axhline(0.0, color=c_base, linestyle="--", linewidth=1.1, label="B200 Baseline")
    ax2.plot(
        x2, y2, "s-", color=c_line, linewidth=1.6, markersize=4.5,
        label="MXFP4 / NVFP4 Formats", zorder=3,
    )
    ax2.axvline(36, color=c_sel, linestyle=":", linewidth=1.0, alpha=0.85, zorder=2)
    ax2.plot(
        [36], [s2.loc[37]], marker="o", markersize=8.5,
        markerfacecolor="none", markeredgecolor=c_sel, markeredgewidth=1.4, zorder=4,
    )
    ax2.annotate(
        r"36\,bit",
        xy=(36, s2.loc[37]),
        xytext=(36.9, -0.18),
        arrowprops=dict(arrowstyle="->", color=c_sel, lw=0.95),
        color=c_sel,
        fontsize=9.5,
    )
    ax2.set_title("(b)", pad=5)
    ax2.set_xlabel("Stage-6 Shifter Width (bit)")
    ax2.set_ylabel(r"Worst-Bucket $\Delta\mathrm{Hit@1ULP}$ (\%)")
    ax2.set_xticks(x2)
    ax2.set_ylim(-0.62, 0.10)
    ax2.grid(True, linestyle=":", linewidth=0.45, alpha=0.55)
    ax2.legend(loc="lower right", frameon=True, framealpha=0.92, edgecolor="#cccccc")

    fig.tight_layout(w_pad=1.6)
    pdf_path = FIG_DIR / "s3_s6_width_sweep.pdf"
    png_path = FIG_DIR / "s3_s6_width_sweep.png"
    fig.savefig(pdf_path, bbox_inches="tight", pad_inches=0.03)
    fig.savefig(png_path, dpi=300, bbox_inches="tight", pad_inches=0.03)
    print(f"[plot] Saved {pdf_path} and {png_path}")


if __name__ == "__main__":
    main()
