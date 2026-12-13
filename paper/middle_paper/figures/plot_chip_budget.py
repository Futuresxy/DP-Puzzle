"""Reproduce the 11-configuration core counts and peak throughput from the fixed DSE profile."""
import json
from pathlib import Path
import sys

import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np

HERE = Path(__file__).resolve().parent
DSE = HERE.parents[2] / "ratio_dse"
sys.path.insert(0, str(DSE))
from area_model.chip import Chip, MODES, number


def main():
    config = DSE / "configs" / "canonical_qwen3_32b.json"
    cfg = json.loads(config.read_text())
    chip = Chip(config.parent / cfg["hardware"], cfg)
    _, physical, active = chip.hardware(**{
        key: number(cfg[key]) for key in ("alpha", "beta", "area_scale", "power_scale")
    })
    baseline = chip.rate[chip.base] * active[chip.base]
    ideal = chip.rate * np.asarray(physical)[:, None] / baseline
    effective = chip.rate * active / baseline
    plt.rcParams.update({"pdf.fonttype": 42, "font.size": 10, "font.family": "DejaVu Sans"})
    fig, (cores, rates) = plt.subplots(1, 2, figsize=(9, 5.9), sharey=True,
                                      gridspec_kw={"width_ratios": [1, 1.85]})
    fig.subplots_adjust(left=.10, right=.98, bottom=.11, top=.86, wspace=.12)
    y = np.arange(len(chip.ratios))
    cores.barh(y, physical, height=.84, color="#e0e5e9")
    colors = ["#355479", "#00847a", "#c55b1e"]
    for i, color in enumerate(colors):
        pos = y + (i - 1) * .25
        cores.barh(pos, active[:, i], height=.20, color=color)
        rates.barh(pos, effective[:, i], height=.20, color=color)
        rates.hlines(pos, effective[:, i], ideal[:, i], color=color, linewidth=1.5,
                     linestyle="dashed")
        for j in y:
            if ideal[j, i] > effective[j, i]:
                rates.plot(ideal[j, i], pos[j], marker="|", color=color, ms=6)
    cores.set_yticks(y, chip.ratios)
    cores.set_ylim(len(y)-.5, -.5)
    cores.set_xticks(np.arange(0, 37, 6))
    rates.set_xticks(np.arange(0, 3.51, .5))
    rates.set_xlim(0, max(ideal.max() + .1, 3))
    rates.axvline(1, color="#202831", lw=1, ls=":", zorder=0)
    for ax, label in zip((cores, rates), ("(a) Core count", "(b) Throughput relative to 1:2:4")):
        ax.set_xlabel(label, labelpad=8)
        ax.set_axisbelow(True)
        ax.grid(axis="x", color="#d5d9db", linewidth=.55)
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.tick_params(axis="y", length=0, pad=7)
    handles = [Line2D([], [], lw=6, color=c, label=m) for c, m in zip(colors, MODES)]
    handles.append(Line2D([], [], lw=6, color="#e0e5e9", label="Physical cores"))
    handles.append(Line2D([], [], ls="--", color="#53595c", label="Area-only limit"))
    fig.legend(handles=handles, loc="upper center", ncol=5, frameon=False,
               bbox_to_anchor=(.51, .968), columnspacing=1.55, handlelength=1.7)
    fig.savefig(HERE / "chip-budget-11.pdf", bbox_inches="tight", metadata={"CreationDate": None})


if __name__ == "__main__":
    main()
