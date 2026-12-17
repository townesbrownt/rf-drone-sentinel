"""Bit-width study for the fixed-point channelizer (milestone M3).

1. One word at a time, others held wide: SNR loss vs bits for ADC, coefficients, FIR output, FFT, twiddles.
2. ADC headroom tradeoff with a strong nearby emitter: clipping vs quantization noise.
3. Chosen FPGA config: SNR loss and per-burst Pd vs the float model.
Writes results/bitwidth.json and docs/img/bitwidth.png. Usage: uv run python scripts/run_bitwidth_study.py
"""

import json
from dataclasses import asdict, replace

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from sentinel.bench import scene_emitters
from sentinel.dsp import N_CH, channel_freqs, channelize, detect
from sentinel.fixed import FxConfig, channelize_fx, coefficients, quantize_input, to_float
from sentinel.metrics import match
from sentinel.sim import WIDEBAND, ElrsLink, render

FS, FC = WIDEBAND["fs"], WIDEBAND["fc"]
WIDE = FxConfig(b_in=16, b_coef=24, b_fir=30, b_fft=30, b_tw=24)
CHOSEN = FxConfig()  # the FPGA config: see FxConfig defaults
SWEEPS = {"b_in": range(8, 15, 2),  # below 8 bits the noise rounds to zero: not an SNR loss any more
           "b_coef": range(8, 21, 2), "b_fir": range(8, 21, 2),
          "b_fft": range(8, 21, 2), "b_tw": range(6, 19, 2)}


def snr_loss_db(iq, y_float, cfg, mask=None):
    """Extra noise from fixed point, relative to the unit thermal noise floor per channel.
    `mask` (frames x channels) restricts the average to the cells of interest."""
    yf = to_float(*channelize_fx(*quantize_input(iq, cfg), cfg), cfg)
    e = np.abs(yf - y_float) ** 2
    return float(10 * np.log10(1 + (e[mask].mean() if mask is not None else e.mean())))


def label_mask(labels, shape, name):
    """Channel output cells covered by one emitter's bursts."""
    mask = np.zeros(shape, bool)
    f = channel_freqs(FC, FS)
    for lab in labels:
        if lab.emitter == name:
            t = slice(int(lab.start_s * FS / N_CH), int(lab.stop_s * FS / N_CH) + 1)
            mask[t, np.abs(f - lab.freq_hz) <= lab.bw_hz / 2] = True
    return mask


def far_rejection_db(cfg):
    """Worst leakage of the quantized prototype more than 1.5 channels from centre, relative to passband."""
    hq, _ = coefficients(cfg)
    resp = np.abs(np.fft.fft(hq.ravel().astype(float), 1 << 16))
    f = np.fft.fftfreq(1 << 16) * N_CH  # in channel widths
    return float(20 * np.log10(resp[np.abs(f) > 1.5].max() / resp[0]))


def pd_float_vs_fixed(cfg, snrs=(-3, 0, 3), seeds=range(50, 56)):
    out = []
    for snr in snrs:
        pf = px = n = 0
        for seed in seeds:
            iq, labels = render([ElrsLink(mode="lora200", snr_db=snr, rx_snr_db=snr, seed=seed)], 0.1, seed=seed)
            pf += match(detect(channelize(iq), FS, FC), labels)[0].sum()
            yfx = to_float(*channelize_fx(*quantize_input(iq, cfg), cfg), cfg)
            px += match(detect(yfx, FS, FC), labels)[0].sum()
            n += len(labels)
        out.append(dict(snr_db=snr, pd_float=float(pf / n), pd_fixed=float(px / n), bursts=n))
    return out


def main():
    iq, _ = render(scene_emitters(2), 0.02, seed=2, **WIDEBAND)  # 2 drones among confusers
    y = channelize(iq)
    def cfg_for(k, b):  # the FFT word must hold the FIR output, so the FFT sweep narrows both
        return replace(WIDE, b_fft=b, b_fir=b) if k == "b_fft" else replace(WIDE, **{k: b})

    sweeps = {k: [dict(bits=b, loss_db=snr_loss_db(iq, y, cfg_for(k, b))) for b in v] for k, v in SWEEPS.items()}
    # Coefficient bits barely add noise; they set how well strong signals are kept out of other channels.
    for r in sweeps["b_coef"]:
        r["far_rejection_db"] = far_rejection_db(replace(WIDE, b_coef=r["bits"]))
    # Near-far: a drone 60 dB above the noise in its 500 kHz (close to the sensor) plus a 0 dB one far away.
    # Loss is measured only in the weak drone's cells: that is where clipping or quantization hurts detection.
    # Both are constant-envelope (crest factor ~0 dB); a high-PAPR emitter (OFDM video) needs ~10 dB more.
    strong, slabs = render([ElrsLink("near", snr_db=60, seed=1), ElrsLink("far", snr_db=0, seed=2)], 0.02, seed=3)
    ys = channelize(strong)
    weak = label_mask(slabs, ys.shape, "far")
    headroom = {b: [dict(headroom_db=h, loss_db=snr_loss_db(strong, ys, replace(WIDE, b_in=b, headroom_db=h), weak))
                    for h in range(0, 61, 6)] for b in (8, 12, 14)}
    chosen = dict(config=asdict(CHOSEN), loss_db_scene=snr_loss_db(iq, y, CHOSEN),
                  loss_db_near_far=snr_loss_db(strong, ys, CHOSEN, weak), pd=pd_float_vs_fixed(CHOSEN))
    res = dict(sweeps=sweeps, headroom=headroom, chosen=chosen)
    with open("results/bitwidth.json", "w") as f:
        json.dump(res, f, indent=1)

    fig, (a, b) = plt.subplots(1, 2, figsize=(12, 4.5))
    for k, v in sweeps.items():
        a.plot([r["bits"] for r in v], [max(r["loss_db"], 1e-4) for r in v], "o-", label=k)
    a.axhline(0.1, color="gray", ls="--", lw=0.8)
    a.set(yscale="log", xlabel="Bits (others held wide)", ylabel="SNR loss (dB)",
          title="Channelizer SNR loss vs word width")
    a.legend()
    for bits, v in headroom.items():
        b.plot([r["headroom_db"] for r in v], [max(r["loss_db"], 1e-4) for r in v], "o-", label=f"{bits}-bit ADC")
    b.set(yscale="log", xlabel="ADC full scale above noise RMS (dB)", ylabel="SNR loss (dB)",
          title="Weak (0 dB) drone's SNR loss next to a +60 dB drone")
    b.legend()
    for ax in (a, b):
        ax.grid(alpha=0.3, which="both")
    fig.savefig("docs/img/bitwidth.png", dpi=110, bbox_inches="tight")
    for k, v in sweeps.items():
        print(k, " ".join(f"{r['bits']}:{r['loss_db']:.3f}" + (f"/{r['far_rejection_db']:.0f}dB" if "far_rejection_db" in r else "")
                          for r in v))
    for bits, v in headroom.items():
        print(f"adc{bits}", " ".join(f"{r['headroom_db']}:{r['loss_db']:.2f}" for r in v))
    print("chosen", json.dumps(chosen))


if __name__ == "__main__":
    main()
