"""Render emitters into one complex-baseband capture with ground-truth labels.

Noise convention: complex AWGN with unit total power per sample, so the noise density is
N0 = 1/fs. A burst with SNR `snr_db` in bandwidth `bw_hz` gets power 10^(snr/10) * bw / fs.
That keeps SNR meaningful per signal, independent of the capture sample rate.
"""

from dataclasses import dataclass, replace

import numpy as np

from .waveforms import tone

WIDEBAND = dict(fs=32e6, fc=915e6)  # covers 899-931 MHz, the whole 902-928 MHz band
RTLSDR_SLICE = dict(fs=2.4e6, fc=915e6)  # what an RTL-SDR v4 sees at once


@dataclass
class Multipath:
    """Rician channel of one emitter: a direct path plus N scattered paths with their own delay and Doppler.

    Because the paths keep their geometry for the whole scene, fades depend on both hop channel and time, as they
    do outdoors. Mean power gain is 1, so a label's SNR is the average SNR, not the SNR of that burst.
    """

    k_db: float = 12.0  # direct over scattered power; 12-14 dB measured air to ground at 970 MHz (verified-specs.md)
    delay_s: float = 100e-9  # mean of the exponentially distributed path delays
    doppler_hz: float = 60.0  # 20 m/s at 915 MHz
    paths: int = 6
    seed: int = 0

    def __post_init__(self):
        rng = np.random.default_rng(self.seed)
        k = 10 ** (self.k_db / 10)
        n = self.paths
        self._gain = np.r_[np.sqrt(k / (k + 1)), np.full(n, np.sqrt(1 / (k + 1) / n))]
        self._delay = np.r_[0.0, rng.exponential(self.delay_s, n)]
        self._dopp = self.doppler_hz * np.cos(rng.uniform(0, 2 * np.pi, n + 1))
        self._phase = rng.uniform(0, 2 * np.pi, n + 1)

    def apply(self, x, fs, t0, freq_hz):
        y = np.zeros_like(x)
        for g, tau, fd, ph in zip(self._gain, self._delay, self._dopp, self._phase):
            d = int(round(tau * fs))
            if d >= len(x):
                continue
            rot = tone(fd, fs, len(x), (ph + 2 * np.pi * (fd * t0 - freq_hz * tau)) % (2 * np.pi))
            y[d:] += np.float32(g) * x[: len(x) - d] * rot[d:]
        return y


def render(emitters, duration_s, fs=32e6, fc=915e6, seed=0, noise=True, multipath=None):
    """Return (iq complex64, labels). Bursts outside the captured band are dropped, not aliased.
    multipath: optional {emitter name: Multipath}."""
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
            if multipath and burst.emitter in multipath:
                x = multipath[burst.emitter].apply(x, fs, burst.start_s, burst.freq_hz)
            amp = np.sqrt(10 ** (burst.snr_db / 10) * burst.bw_hz / fs)
            mix = tone(offset, fs, len(x), rng.uniform(0, 2 * np.pi))
            mix *= x
            mix *= np.float32(amp)
            iq[i0 : i0 + len(x)] += mix
            labels.append(replace(burst, start_s=i0 / fs, stop_s=(i0 + len(x)) / fs))
    labels.sort(key=lambda b: b.start_s)
    return iq, labels
