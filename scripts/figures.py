"""README figures, drawn only from the stored results dicts (results/*.json), in the theme of scripts/theme.py.

The results scripts call these after writing their JSON. To restyle without re-running anything:
    uv run python scripts/make_figures.py
"""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from theme import MARKERS, MONO, PAPER, SEQUENTIAL, SERIES, caption, use_paper


def pd_vs_snr(res, out="docs/img/pd_vs_snr.png"):
    use_paper()
    curves, noise = res["pd_vs_snr"], res["noise_only"]
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    for k, (mode, pts) in enumerate(curves.items()):
        ax.plot([r["snr_db"] for r in pts], [r["pd"] for r in pts], marker=MARKERS[k], color=SERIES[k],
                label=mode, markeredgecolor=PAPER["bg"], markeredgewidth=1.2)
    ax.set(xlabel="Burst SNR in its own bandwidth (dB)", ylabel="Per-burst Pd", ylim=(-0.03, 1.05),
           title=f"ELRS burst detection, PFB + OS-CFAR "
           f"({noise['false_detections']} false alarms in {noise['seconds']:.0f} s of noise)")
    ax.legend(loc="lower right")
    caption(ax, "FIG. 2  ·  SIMULATED SCENES")
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)


def bitwidth(res, out="docs/img/bitwidth.png"):
    use_paper()
    fig, (a, b) = plt.subplots(1, 2, figsize=(12.5, 4.6))
    for k, (name, v) in enumerate(res["sweeps"].items()):
        a.plot([r["bits"] for r in v], [max(r["loss_db"], 1e-4) for r in v], marker=MARKERS[k], color=SERIES[k],
               label=name, markeredgecolor=PAPER["bg"], markeredgewidth=1.2)
    a.axhline(0.1, color=PAPER["muted"], ls="--", lw=0.9)
    a.set(yscale="log", xlabel="Bits (others held wide)", ylabel="SNR loss (dB)",
          title="Channelizer SNR loss vs word width")
    a.legend()
    for k, (bits, v) in enumerate(res["headroom"].items()):
        b.plot([r["headroom_db"] for r in v], [max(r["loss_db"], 1e-4) for r in v], marker=MARKERS[k],
               color=SERIES[k], label=f"{bits}-bit ADC", markeredgecolor=PAPER["bg"], markeredgewidth=1.2)
    b.set(yscale="log", xlabel="ADC full scale above noise RMS (dB)", ylabel="SNR loss (dB)",
          title="Weak (0 dB) drone's SNR loss next to a +60 dB drone")
    b.legend()
    for ax in (a, b):
        ax.grid(True, which="both")
        ax.grid(which="minor", alpha=0.45)
    caption(a, "FIG. 4  ·  FIXED-POINT MODEL")
    caption(b, "FIG. 5  ·  FIXED-POINT MODEL")
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)


def confusion(cm, classes, test_scenes, out="docs/img/confusion.png"):
    use_paper()
    cm = np.asarray(cm)
    norm = cm / np.maximum(cm.sum(axis=1, keepdims=True), 1)
    fig, ax = plt.subplots(figsize=(6.8, 5.8))
    ax.imshow(norm, cmap=SEQUENTIAL, vmin=0, vmax=1)
    ax.grid(False)
    for s in ax.spines.values():
        s.set_visible(False)
    # 2 px of paper between cells, so neighbouring counts read as separate marks
    ax.set_xticks(np.arange(len(classes) + 1) - 0.5, minor=True)
    ax.set_yticks(np.arange(len(classes) + 1) - 0.5, minor=True)
    ax.grid(which="minor", color=PAPER["bg"], linewidth=2)
    ax.tick_params(which="minor", length=0)
    for i in range(len(classes)):
        for j in range(len(classes)):
            ax.text(j, i, cm[i, j], ha="center", va="center", fontsize=8.5, family=MONO,
                    color=PAPER["bg"] if norm[i, j] > 0.5 else PAPER["ink"])
    ax.set(xticks=range(len(classes)), yticks=range(len(classes)), xticklabels=classes, yticklabels=classes,
           xlabel="Predicted", ylabel="True (overlapping label)",
           title=f"Gradient boosting, per detection ({test_scenes} test scenes)")
    ax.tick_params(length=0)
    caption(ax, "FIG. 3  ·  SIMULATED SCENES")
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
