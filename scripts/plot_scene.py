"""Render a mixed 902-928 MHz scene and save a waterfall with ground-truth boxes.

Usage: uv run python scripts/plot_scene.py [out.png]
"""

import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Rectangle
from scipy.signal import spectrogram

from sentinel.sim import WIDEBAND, AmiMeter, ElrsLink, LoRaWanNode, RfidReader, ZWaveNode, render

COLORS = dict(elrs_tx="red", elrs_rx="orange", lorawan="cyan", rfid="lime", ami="magenta", zwave="yellow")


def main(out="docs/img/scene.png", duration=0.25):
    emitters = [
        ElrsLink("elrs_lora200", "lora200", snr_db=15, seed=1),
        ElrsLink("elrs_fsk1000", "fsk1000", snr_db=15, seed=2, cfo_hz=4e3),
        LoRaWanNode(snr_db=12, mean_interval_s=0.05),
        RfidReader(snr_db=12, dwell_s=0.1),
        AmiMeter(snr_db=12, mean_interval_s=0.02),
        ZWaveNode(snr_db=12, mean_interval_s=0.05),
    ]
    iq, labels = render(emitters, duration, seed=0, **WIDEBAND)
    fs, fc = WIDEBAND["fs"], WIDEBAND["fc"]
    f, t, s = spectrogram(iq, fs, nperseg=1024, noverlap=0, return_onesided=False)
    f, s = np.fft.fftshift(f), np.fft.fftshift(s, axes=0)
    fig, ax = plt.subplots(figsize=(12, 6))
    ax.pcolormesh((f + fc) / 1e6, t * 1e3, 10 * np.log10(s.T + 1e-12), shading="auto", cmap="viridis")
    for b in labels:
        ax.add_patch(Rectangle(((b.freq_hz - b.bw_hz / 2) / 1e6, b.start_s * 1e3), b.bw_hz / 1e6,
                               (b.stop_s - b.start_s) * 1e3, fill=False, lw=0.6, ec=COLORS[b.kind]))
    ax.set(xlim=(901, 929), xlabel="Frequency (MHz)", ylabel="Time (ms)",
           title=f"Simulated 902-928 MHz scene, ground-truth boxes ({len(labels)} bursts)")
    ax.legend(handles=[Rectangle((0, 0), 1, 1, fill=False, ec=c, label=k) for k, c in COLORS.items()],
              loc="upper right", fontsize=8)
    fig.savefig(out, dpi=110, bbox_inches="tight")
    print(f"wrote {out}: {len(labels)} labelled bursts")


if __name__ == "__main__":
    main(*sys.argv[1:2])
