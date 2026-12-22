"""One visual theme for every figure, the demo page and the GIF: "bench instrument" (Copper palette).

The demo page is the instrument's screen (dark, teal phosphor waterfall, copper for drones). The README charts are
figures in its printed manual (cream paper, dark ink, the same copper and teal). docs/sentinel.css carries the same
hex values as CSS variables, and tests/test_site.py checks that the two agree.

Fonts: IBM Plex Sans Condensed and IBM Plex Mono if installed, otherwise matplotlib's default sans.
"""

import matplotlib
from matplotlib.colors import LinearSegmentedColormap

# Instrument screen (dark): the demo page and the waterfall image.
SCREEN = dict(bg="#14100C", panel="#211A14", line="#4A3C30", text="#F5EDE4", muted="#B8A898",
              drone="#D07A45", teal="#6FB7A7")
# Waterfall: 0-30 dB over the noise floor, dark -> teal -> cream. Drones are boxed in copper on top of it, so the
# image itself holds no copper or orange.
WATERFALL = LinearSegmentedColormap.from_list(
    "bench_waterfall", ["#14100C", "#1D2A26", "#2F5A52", "#6FB7A7", "#CFE6DC", "#F5EDE4"])

# Manual page (light): README charts.
PAPER = dict(bg="#F5EDE4", ink="#14100C", muted="#5C4E40", grid="#DCCFBE", rule="#C0581C")
# Categorical series, in this fixed order, never cycled. Checked for lightness, chroma, colour-blind separation and
# 3:1 contrast on PAPER["bg"] with the dataviz palette validator.
SERIES = ["#C0581C", "#008A75", "#8452B5", "#A07A00", "#2D6FC4"]
MARKERS = ["o", "s", "^", "D", "v"]
# Sequential, one hue light -> dark, for counts on paper (confusion matrix).
SEQUENTIAL = LinearSegmentedColormap.from_list("bench_seq", ["#F5EDE4", "#E9B48E", "#C0581C", "#6B2A0A"])

# Ground-truth classes over a dark waterfall (scene figure). Checked on SCREEN["bg"]; ELRS uplink and downlink share
# copper and differ by line style.
SCENE_KINDS = dict(elrs_tx=("#E8763A", "-"), elrs_rx=("#E8763A", "--"), lorawan=("#9B7BE0", "-"),
                   rfid=("#B8921A", "-"), ami=("#4D8FE0", "-"), zwave=("#D9558A", "-"))

SANS = ["IBM Plex Sans Condensed", "DejaVu Sans"]
MONO = ["IBM Plex Mono", "DejaVu Sans Mono"]


def use_paper():
    """Matplotlib defaults for a manual-page figure."""
    matplotlib.rcParams.update({
        "figure.facecolor": PAPER["bg"], "axes.facecolor": PAPER["bg"], "savefig.facecolor": PAPER["bg"],
        "font.family": "sans-serif", "font.sans-serif": SANS, "font.monospace": MONO, "font.size": 10,
        "text.color": PAPER["ink"], "axes.labelcolor": PAPER["ink"], "xtick.color": PAPER["muted"],
        "ytick.color": PAPER["muted"], "axes.edgecolor": PAPER["ink"], "axes.linewidth": 0.9,
        "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": PAPER["grid"],
        "grid.linewidth": 0.6, "axes.titlesize": 11, "axes.titleweight": "bold", "axes.titlelocation": "left",
        "axes.titlepad": 20, "axes.labelsize": 10, "axes.prop_cycle": matplotlib.cycler(color=SERIES),
        "lines.linewidth": 2, "lines.markersize": 6.5, "legend.frameon": False, "legend.fontsize": 9,
        "xtick.labelsize": 9, "ytick.labelsize": 9, "savefig.dpi": 140,
    })


def caption(ax, label):
    """Stamped figure label above the title, like a printed manual: 'FIG. 2'."""
    ax.text(0, 1.0, label, transform=ax.transAxes, ha="left", va="bottom", family=MONO, fontsize=8,
            color=PAPER["rule"], weight="bold")
