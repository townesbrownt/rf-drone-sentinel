"""Unit-power complex baseband waveforms, built from instantaneous frequency.

Every generator returns the instantaneous frequency (Hz, relative to the carrier)
at sample rate fs; `to_iq` integrates it into a constant-envelope signal. Building
everything from frequency keeps chirps and FSK phase-continuous, like a real radio.
"""

import numpy as np


def to_iq(inst_freq_hz, fs, phase0=0.0):
    phase = phase0 + 2 * np.pi * np.cumsum(inst_freq_hz) / fs
    return np.exp(1j * phase).astype(np.complex64)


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

    def up(s):
        return ((t + s / m) % 1.0 - 0.5) * bw

    down = -up(0)
    parts = [up(0)] * preamble + [up(8), up(16)]  # sync word 0x12 -> symbols 8, 16 (SX127x private network)
    parts += [down, down, down[: n // 4]]
    parts += [up(int(s)) for s in payload]
    return np.concatenate(parts)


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
