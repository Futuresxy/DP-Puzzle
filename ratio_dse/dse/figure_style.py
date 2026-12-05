"""Vector figure typography for the standalone 10-pt IEEEtran manuscript."""
import os
import shutil
from pathlib import Path

TEX_POINTS_PER_INCH = 72.27
COLUMN_WIDTH = 252 / TEX_POINTS_PER_INCH
TEXT_WIDTH = 516 / TEX_POINTS_PER_INCH


def configure(cache: Path) -> None:
    """Use IEEEtran's Times text family when LaTeX is installed, else fall back cleanly."""
    os.environ.setdefault("MPLCONFIGDIR", str(cache))
    import matplotlib

    matplotlib.use("Agg")
    use_tex = shutil.which("latex") is not None
    params = {
        "font.family": "serif",
        "font.serif": ["Computer Modern Roman", "DejaVu Serif", "Times New Roman"],
        "font.size": 10,
        "text.usetex": use_tex,
        "axes.titlesize": 10,
        "axes.titleweight": "normal",
        "axes.labelsize": 10,
        "axes.linewidth": 0.55,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "xtick.labelsize": 10,
        "ytick.labelsize": 10,
        "legend.fontsize": 10,
    }
    if use_tex:
        params["text.latex.preamble"] = r"\usepackage[T1]{fontenc}\renewcommand{\rmdefault}{ptm}"
    matplotlib.rcParams.update(params)
