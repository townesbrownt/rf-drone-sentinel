"""Detection metrics for the float pipeline: per-burst Pd vs SNR and false alarms per hour.

Writes results/detection_metrics.json and docs/img/pd_vs_snr.png. Deterministic (fixed seeds).
Usage: uv run python scripts/run_detection_metrics.py
"""

import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from sentinel.dsp import channelize, detect
from sentinel.metrics import match
from sentinel.sim import WIDEBAND, ElrsLink, render

FS, FC = WIDEBAND["fs"], WIDEBAND["fc"]
SNRS = list(range(-9, 13, 3))
MODES = ["lora25", "lora200", "lora250", "fsk1000"]


def pd_curve(mode, seeds=(0, 1), dur=0.25):
    out = []
    for snr in SNRS:
        hits = total = 0
        for seed in seeds:
            iq, labels = render([ElrsLink(mode=mode, snr_db=snr, rx_snr_db=snr, seed=seed)], dur, seed=100 + seed)
            hit, _ = match(detect(channelize(iq), FS, FC), labels)
            hits, total = hits + hit.sum(), total + len(labels)
        out.append(dict(snr_db=snr, pd=hits / total, bursts=total))
    return out


def false_alarms(n_scenes=160, dur=0.25):
    count = sum(len(detect(channelize(render([], dur, seed=1000 + s)[0]), FS, FC)) for s in range(n_scenes))
    hours = n_scenes * dur / 3600
    # 95% upper bound for a Poisson count (exact for 0 events: 3.0); reported because counts are small
    from scipy.stats import chi2
    ub = chi2.ppf(0.95, 2 * (count + 1)) / 2
    return dict(false_detections=count, seconds=n_scenes * dur, per_hour=count / hours, per_hour_95ub=ub / hours)


def main():
    res = dict(config=dict(fs=FS, channels=256, avg_frames=8, pfa_per_cell_nominal=1e-6),
               pd_vs_snr={m: pd_curve(m) for m in MODES}, noise_only=false_alarms())
    with open("results/detection_metrics.json", "w") as f:
        json.dump(res, f, indent=1)
    fig, ax = plt.subplots(figsize=(7, 4))
    for m in MODES:
        ax.plot(SNRS, [r["pd"] for r in res["pd_vs_snr"][m]], "o-", label=m)
    ax.set(xlabel="Burst SNR in its own bandwidth (dB)", ylabel="Per-burst Pd",
           title=f"ELRS burst detection, PFB + OS-CFAR "
           f"({res['noise_only']['false_detections']} false alarms in {res['noise_only']['seconds']:.0f} s of noise)")
    ax.grid(alpha=0.3)
    ax.legend()
    fig.savefig("docs/img/pd_vs_snr.png", dpi=110, bbox_inches="tight")
    for m in MODES:
        print(m, " ".join(f"{r['snr_db']:+d}:{r['pd']:.2f}" for r in res["pd_vs_snr"][m]))
    print("noise only:", res["noise_only"])


if __name__ == "__main__":
    main()
