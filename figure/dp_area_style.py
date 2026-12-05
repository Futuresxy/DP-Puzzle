"""Shared typography, colors and rendering for DP functional plots."""
import hashlib
import math
import os

os.environ.setdefault('MPLCONFIGDIR', '/tmp/dp-share-matplotlib')
import matplotlib
matplotlib.use('Agg')
from matplotlib import font_manager
import matplotlib.pyplot as plt


CATEGORY_STYLE = {
    'Mantissa & scale multiplication': ('Multiplication', '#1F77B4'),
    'SOP accumulation': ('Addition & accumulation', '#AEC7E8'),
    'Alignment & shift delta': ('Alignment & shifting', '#FF7F0E'),
    'Exponent processing': ('Exponent processing', '#2CA02C'),
    'Data unpacking': ('Data unpacking', '#98DF8A'),
    'LZD, normalization & rounding': ('Norm & round', '#FFBB78'),
    'Others': ('Others', '#AAAAAA'),
}
LABELS, COLORS = zip(*CATEGORY_STYLE.values())
SERIF_FONTS = ['Times New Roman', 'Liberation Serif', 'Nimbus Roman', 'DejaVu Serif']


def values_for(rows, column):
    values = [float(row[column]) for row in rows]
    if not all(math.isfinite(value) and value >= 0 for value in values) or sum(values) <= 0:
        raise ValueError(f'{column} requires finite nonnegative values with a positive sum')
    return values


def donut(ax, values, label, unit, label_size=14, *, colors=COLORS):
    wedges, _, _ = ax.pie(
        values, colors=colors, startangle=90, counterclock=False,
        autopct=lambda percentage: f'{percentage:.1f}%' if percentage else '',
        pctdistance=.79, wedgeprops={'width': .43, 'edgecolor': 'white', 'linewidth': .8},
        textprops={'fontsize': 11, 'color': 'black'},
    )
    if label:
        ax.text(0, .10, label, ha='center', va='center', fontsize=label_size, fontweight='bold')
    ax.text(0, -.10 if label else 0, f'{sum(values):,.3f} {unit}',
            ha='center', va='center', fontsize=12)
    return wedges


def save_figure(fig, path, dpi, metadata):
    fig.savefig(path, dpi=dpi, bbox_inches='tight', facecolor='white', metadata=metadata)
    plt.close(fig)


def figure_metadata(data_path, font):
    input_hash = hashlib.sha256(data_path.read_bytes()).hexdigest()
    return {'Description': f'{data_path.name} SHA-256 {input_hash}. Font: {font}. '
                           'Values are unadjusted exclusive cell sums.'}
