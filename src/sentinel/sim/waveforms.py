"""Unit-power complex baseband waveforms, built from instantaneous frequency.

Every generator returns the instantaneous frequency (Hz, relative to the carrier)
at sample rate fs; `to_iq` integrates it into a constant-envelope signal. Building
everything from frequency keeps chirps and FSK phase-continuous, like a real radio.
"""

import numpy as np


def cis(phase):
    """exp(1j * phase) as complex64. Wrapping the float64 phase to [-pi, pi] first lets float32 cos/sin
    (SIMD, ~5x faster than complex128 exp) keep ~2e-7 rad accuracy even when the phase is huge."""
    p = (phase - 2 * np.pi * np.round(phase / (2 * np.pi))).astype(np.float32)
    out = np.empty(len(p), np.complex64)
    np.cos(p, out=out.real)
    np.sin(p, out=out.imag)
    return out


def tone(freq_hz, fs, n, phase0=0.0, block=4096):
    """exp(1j * (2 pi f t + phase0)) for n samples, complex64: one block of samples times one phase step
    per block, so a long tone costs a multiply per sample instead of a cos and a sin."""
    w = 2 * np.pi * freq_hz / fs
    nb = -(-n // block)
    return (cis(phase0 + w * block * np.arange(nb))[:, None] * cis(w * np.arange(block))).ravel()[:n]


def to_iq(inst_freq_hz, fs, phase0=0.0):
    return cis(phase0 + 2 * np.pi * np.cumsum(inst_freq_hz) / fs)


def lora_symbol_samples(sf, bw, fs):
    # shortcut: rounded when fs*2^SF/bw is not an integer (e.g. 2.4 MS/s); chirp slope error < 1 sample per symbol.
    return int(round(fs * 2**sf / bw))


def lora_freq(sf, bw, fs, payload, preamble=8):
    """LoRa frame: `preamble` upchirps, 2 sync-word symbols, 2.25 downchirps, then payload symbols.

    Symbol value s cyclically shifts the upchirp start frequency by s*bw/2^SF.
    """
    n = lora_symbol_samples(sf, bw, fs)
    t = np.arange(n) / n
    m = 2**sf

    up0 = (t - 0.5) * bw
    if n % m == 0:  # symbol s is up0 rotated by s*n/m samples: copy rows of a doubled table, no float math
        rows = np.lib.stride_tricks.sliding_window_view(np.r_[up0, up0], n)

        def up(s):
            return rows[np.asarray(s, int) * (n // m)]
    else:
        def up(s):  # one row per symbol value in s
            return ((t + np.asarray(s, float)[:, None] / m) % 1.0 - 0.5) * bw

    down = -up([0])[0]
    head = up([0] * preamble + [8, 16]).ravel()  # sync word 0x12 -> symbols 8, 16 (SX127x private network)
    return np.concatenate([head, down, down, down[: n // 4], up(payload).ravel()])


def lora_payload_len(sf, bw, toa_s, preamble=8):
    """Payload symbol count that makes the frame last toa_s (header symbols = preamble + 4.25)."""
    return max(1, int(round(toa_s * bw / 2**sf - (preamble + 4.25))))


def fsk_freq(bits, bitrate, deviation, fs, bt=None):
    """2-FSK (bt=None) or GFSK with Gaussian bandwidth-time product bt."""
    n = int(round(len(bits) * fs / bitrate))
    idx = np.minimum((np.arange(n) * bitrate / fs).astype(int), len(bits) - 1)
    nrz = 2.0 * np.asarray(bits, dtype=float)[idx] - 1.0
    if bt is not None:
        sps = fs / bitrate
        sigma = np.sqrt(np.log(2)) / (2 * np.pi * bt) * sps
        k = np.arange(-int(4 * sigma), int(4 * sigma) + 1)
        g = np.exp(-0.5 * (k / sigma) ** 2)
        nrz = np.convolve(nrz, g / g.sum(), mode="same")
    return deviation * nrz
