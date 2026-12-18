"""Detection metrics for the float pipeline: per-burst Pd vs SNR and false alarms per hour.

Writes results/detection_metrics.json and docs/img/pd_vs_snr.png. Deterministic (fixed seeds).
Usage: uv run python scripts/run_detection_metrics.py
"""

import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from sentinel.bench import pmap
from sentinel.dsp import channelize, detect
from sentinel.metrics import match
from sentinel.sim import WIDEBAND, ElrsLink, render

FS, FC = WIDEBAND["fs"], WIDEBAND["fc"]
SNRS = list(range(-9, 13, 3))
MODES = ["lora25", "lora200", "lora250", "fsk1000"]


SEEDS, DUR = (0, 1), 0.25


def pd_scene(job):
    """(hits, labelled bursts) for one ELRS-only scene."""
    mode, snr, seed = job
    iq, labels = render([ElrsLink(mode=mode, snr_db=snr, rx_snr_db=snr, seed=seed)], DUR, seed=100 + seed)
    hit, _ = match(detect(channelize(iq), FS, FC), labels)
    return int(hit.sum()), len(labels)


def noise_scene(seed):
    return len(detect(channelize(render([], DUR, seed=seed)[0]), FS, FC))


def pd_curves():
    jobs = [(m, snr, seed) for m in MODES for snr in SNRS for seed in SEEDS]
    res = dict(zip(jobs, pmap(pd_scene, jobs)))
    return {m: [dict(snr_db=snr, pd=sum(res[m, snr, s][0] for s in SEEDS) / (tot := sum(res[m, snr, s][1] for s in SEEDS)),
                     bursts=tot) for snr in SNRS] for m in MODES}


def false_alarms(n_scenes=160, dur=DUR):
    count = sum(pmap(noise_scene, [1000 + s for s in range(n_scenes)]))
    hours = n_scenes * dur / 3600
    # 95% upper bound for a Poisson count (exact for 0 events: 3.0); reported because counts are small
    from scipy.stats import chi2
    ub = chi2.ppf(0.95, 2 * (count + 1)) / 2
    return dict(false_detections=count, seconds=n_scenes * dur, per_hour=count / hours, per_hour_95ub=ub / hours)


def main():
    res = dict(config=dict(fs=FS, channels=256, avg_frames=8, pfa_per_cell_nominal=1e-6),
               pd_vs_snr=pd_curves(), noise_only=false_alarms())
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
