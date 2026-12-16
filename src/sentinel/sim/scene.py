"""Render emitters into one complex-baseband capture with ground-truth labels.

Noise convention: complex AWGN with unit total power per sample, so the noise density is
N0 = 1/fs. A burst with SNR `snr_db` in bandwidth `bw_hz` gets power 10^(snr/10) * bw / fs.
That keeps SNR meaningful per signal, independent of the capture sample rate.
"""

from dataclasses import replace

import numpy as np

WIDEBAND = dict(fs=32e6, fc=915e6)  # covers 899-931 MHz, the whole 902-928 MHz band
RTLSDR_SLICE = dict(fs=2.4e6, fc=915e6)  # what an RTL-SDR v4 sees at once


def render(emitters, duration_s, fs=32e6, fc=915e6, seed=0, noise=True):
    """Return (iq complex64, labels). Bursts outside the captured band are dropped, not aliased."""
    rng = np.random.default_rng(seed)
    n = int(round(duration_s * fs))
    if noise:
        iq = rng.standard_normal(2 * n, dtype=np.float32).view(np.complex64)  # float32 pairs: no complex128 copy
        iq *= np.float32(np.sqrt(0.5))
    else:
        iq = np.zeros(n, np.complex64)
    labels = []
    for em in emitters:
        for burst, wave in em.bursts(duration_s, rng):
            offset = burst.freq_hz - fc
            i0 = int(round(burst.start_s * fs))
            if abs(offset) + burst.bw_hz / 2 > fs / 2 or i0 >= n:
                continue
            x = wave(fs, rng)[: n - i0]
            amp = np.sqrt(10 ** (burst.snr_db / 10) * burst.bw_hz / fs)
            mix = np.exp(1j * (2 * np.pi * offset / fs * np.arange(len(x)) + rng.uniform(0, 2 * np.pi)))
            mix = mix.astype(np.complex64)
            mix *= x
            mix *= np.float32(amp)
            iq[i0 : i0 + len(x)] += mix
            labels.append(replace(burst, start_s=i0 / fs, stop_s=(i0 + len(x)) / fs))
    labels.sort(key=lambda b: b.start_s)
    return iq, labels
