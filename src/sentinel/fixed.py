"""Bit-exact fixed-point model of the PFB channelizer: the specification the RTL must reproduce.

Every operation after input quantization is integer (int64). Rounding is convergent (ties to even)
and every stage output saturates to its word width. Twiddles W=1 and W=-j are applied exactly
(a pass-through and a swap/negate in hardware, no multiplier).

Datapath (word widths in FxConfig):
  ADC I/Q (b_in) -> polyphase FIR, 8 taps per branch with b_coef coefficients, exact accumulate,
  round+saturate to b_fir -> sign-extend into b_fft -> radix-2 DIF FFT, 8 stages, each stage
  scales by 1/2 (round+saturate to b_fft), twiddles b_tw -> output in natural channel order.
"""

from dataclasses import dataclass

import numpy as np

from .dsp import N_CH, TAPS, parallel_rows, prototype


@dataclass(frozen=True)
class FxConfig:
    b_in: int = 12  # ADC bits per I and Q
    b_coef: int = 18  # FIR coefficient bits (DSP48 B port is 18)
    b_fir: int = 18  # FIR output / FFT input bits
    b_fft: int = 18  # FFT internal and output bits
    b_tw: int = 18  # twiddle bits (cos/sin)
    headroom_db: float = 48.0  # ADC full scale above the noise RMS: room for a +60 dB nearby drone (bit-width study)

    @property
    def in_scale(self):
        """ADC LSBs per unit of float input (the sim's noise has unit complex RMS)."""
        return (2 ** (self.b_in - 1) - 1) / 10 ** (self.headroom_db / 20)


def rshift_round(x, s):
    """Arithmetic right shift by s with convergent rounding (ties to even): unbiased, so repeated
    halving in the 8 FFT stages adds no DC offset. Negative s is an exact left shift."""
    if s <= 0:
        return x << -s
    # Adding half - 1, plus 1 more when the truncated result is odd, carries into bit s exactly when the
    # remainder is above half, or equal to half with an odd quotient: ties to even in one add and shift.
    return (x + ((1 << (s - 1)) - 1) + ((x >> s) & 1)) >> s


def saturate(x, bits):
    lim = 1 << (bits - 1)
    return np.clip(x, -lim, lim - 1)


def quantize_input(x, cfg):
    """Float complex samples -> (I, Q) int64 at the ADC, clipped like a real converter."""
    s = cfg.in_scale
    return (saturate(np.round(x.real * s).astype(np.int64), cfg.b_in),
            saturate(np.round(x.imag * s).astype(np.int64), cfg.b_in))


def coefficients(cfg, m=N_CH, taps=TAPS):
    h = prototype(m, taps)
    hq = np.round(h / np.abs(h).max() * (2 ** (cfg.b_coef - 1) - 1)).astype(np.int64)
    # Shift so the worst-case branch gain fits b_fir (saturation still guards the -2^(b-1) corner case).
    gain_bits = int(np.ceil(np.log2(np.abs(hq.reshape(taps, m)).sum(axis=0).max())))
    return hq.reshape(taps, m), cfg.b_in + gain_bits - cfg.b_fir


def twiddles(cfg, m=N_CH):
    w = np.exp(-2j * np.pi * np.arange(m // 2) / m)
    one = 2 ** (cfg.b_tw - 1) - 1  # +1.0 is not representable; use the largest code
    return np.round(w.real * one).astype(np.int64), np.round(w.imag * one).astype(np.int64)


def fft_dif(re, im, cfg):
    """Radix-2 decimation-in-frequency FFT over the last axis, natural in, natural out (bit reversal
    undone at the end). Each stage: a' = (a + b) / 2, b' = (a - b) * W / 2, rounded and saturated."""
    m = re.shape[-1]
    wr, wi = twiddles(cfg, m)
    sh = cfg.b_tw - 1  # twiddle fraction bits
    # Trivial twiddles exact: the ROM's largest code is 1 - 2^-sh, which shrank every W=1 butterfly.
    wr[0], wi[0] = 1 << sh, 0
    wr[m // 4], wi[m // 4] = 0, -(1 << sh)
    span, b = m // 2, cfg.b_fft
    while span >= 1:
        re = re.reshape(*re.shape[:-1], -1, 2, span)
        im = im.reshape(*im.shape[:-1], -1, 2, span)
        ar, br, ai, bi = re[..., 0, :], re[..., 1, :], im[..., 0, :], im[..., 1, :]
        k = np.arange(span) * (m // (2 * span))  # twiddle index for this stage
        dr, di = ar - br, ai - bi
        pr = dr * wr[k] - di * wi[k]  # exact products, b_fft + b_tw + 1 bits
        pi = dr * wi[k] + di * wr[k]
        nr, ni = np.empty_like(re), np.empty_like(im)
        nr[..., 0, :], nr[..., 1, :] = saturate(rshift_round(ar + br, 1), b), saturate(rshift_round(pr, sh + 1), b)
        ni[..., 0, :], ni[..., 1, :] = saturate(rshift_round(ai + bi, 1), b), saturate(rshift_round(pi, sh + 1), b)
        re, im = nr.reshape(*re.shape[:-3], m), ni.reshape(*im.shape[:-3], m)
        span //= 2
    rev = bitrev(m)
    return re[..., rev], im[..., rev]


def bitrev(m):
    bits = m.bit_length() - 1
    return np.array([int(f"{k:0{bits}b}"[::-1], 2) for k in range(m)])


def channelize_fx(i, q, cfg, m=N_CH, taps=TAPS):
    """Integer PFB. Returns (Yi, Yq) int64, shape (frames, m), natural FFT order (column 0 is DC)."""
    assert cfg.b_fir <= cfg.b_fft, "FFT word must hold the FIR output"
    hq, fir_shift = coefficients(cfg, m, taps)
    bi, bq = (np.asarray(x, np.int64)[: len(x) // m * m].reshape(-1, m) for x in (i, q))
    n_out = max(len(bi) - taps + 1, 0)
    yi, yq = np.empty((n_out, m), np.int64), np.empty((n_out, m), np.int64)

    def fir(blocks, a, b):  # exact accumulate, then round + saturate to b_fir, sign-extend into b_fft
        acc = blocks[a:b] * hq[0]
        for p in range(1, taps):
            acc += blocks[a + p : b + p] * hq[p]
        return saturate(rshift_round(acc, fir_shift), cfg.b_fir) << (cfg.b_fft - cfg.b_fir)

    def chunk(a, b):  # frames are independent: run cache-sized chunks on all cores
        yi[a:b], yq[a:b] = fft_dif(fir(bi, a, b), fir(bq, a, b), cfg)

    parallel_rows(n_out, chunk, rows=512)  # bigger chunks than the float path: fewer Python-level stage loops
    return yi, yq


def to_float(yi, yq, cfg, m=N_CH, taps=TAPS):
    """Map integer output back to the float model's scale and fftshifted order, for comparison."""
    hq, fir_shift = coefficients(cfg, m, taps)
    h_scale = (2 ** (cfg.b_coef - 1) - 1) / np.abs(prototype(m, taps)).max()
    gain = cfg.in_scale * h_scale * 2.0 ** (cfg.b_fft - cfg.b_fir - fir_shift) / m
    return np.fft.fftshift((yi + 1j * yq) / gain, axes=-1)
