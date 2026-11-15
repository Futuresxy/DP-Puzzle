"""Vector version of the author's baseline breakdown, sized for one IEEE column."""
import hashlib
import math
from plot_area import COLORS, HERE, KEY_FIELDS, LABELS, PAPER, plt, read_index


def main():
    source = HERE / "area.csv"
    rows = read_index(source, KEY_FIELDS)
    values = [float(rows["dp_top", label]["area_um2"]) for label in LABELS]
    assert math.isclose(sum(values), 16165.122154, rel_tol=1e-7)
    labels = ["Multiplication", "Add & accumulate", "Align & shift", "Exponents",
              "Data unpacking", "Normalize & round", "Others"]
    plt.rcParams.update({"font.family": "serif", "font.serif": ["STIXGeneral"],
                         "font.size": 9, "pdf.fonttype": 42, "ps.fonttype": 42})
    fig = plt.figure(figsize=(3.5, 2.6))
    ax = fig.add_axes([.20, .27, .60, .71])
    wedges, _, percentages = ax.pie(
        values, colors=COLORS, startangle=90, counterclock=False,
        autopct=lambda value: f"{value:.1f}%", pctdistance=.79,
        wedgeprops={"width": .44, "edgecolor": "white", "linewidth": .7},
        textprops={"fontsize": 9},
    )
    # Put the narrow 3% slice label outside the ring to avoid its neighbor.
    x, y = percentages[5].get_position()
    percentages[5].set_visible(False)
    ax.annotate(f"{100 * values[5] / sum(values):.1f}%", xy=(x / .79, y / .79),
                xytext=(-.70, 1.06), ha="center", va="center", fontsize=9,
                arrowprops={"arrowstyle": "-", "color": "#555555", "linewidth": .5})
    ax.text(0, 0, "T8H16Q32E64", ha="center", va="center", fontsize=9)
    # Keep the established category colors and clockwise order.
    order = [0, 2, 4, 6, 1, 3, 5]
    fig.legend([wedges[i] for i in order], [labels[i] for i in order],
               loc="lower center", bbox_to_anchor=(.5, .0), ncol=2,
               frameon=False, fontsize=9, handlelength=1.0,
               columnspacing=1.5, handletextpad=.5, labelspacing=.25)
    output = PAPER / "figures/v19_six/v19_dp_top_area_functions.pdf"
    fig.savefig(output, metadata={
        "Title": "Baseline DP area by function",
        "Subject": f"area.csv SHA-256 {hashlib.sha256(source.read_bytes()).hexdigest()}; exclusive cell sums",
        "Creator": "plot_baseline_paper.py",
    })
    plt.close(fig)
    print(output.relative_to(PAPER), f"total={sum(values):.6f} um2")


if __name__ == "__main__":
    main()
