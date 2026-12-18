"""Floating-point golden model of the receive chain: PFB channelizer, CFAR detector, burst extraction.

This is the reference the fixed-point model (M3) and the RTL (M4) must match.
"""

import functools
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np
import scipy.fft
from scipy import ndimage, signal, stats

N_CH, TAPS = 256, 8  # 32 MS/s / 256 = 125 kHz channels: resolves LoRaWAN 125 kHz vs ELRS 500 kHz
ROWS = 256  # frames per work chunk: one chunk's working set (~0.5 MB) stays in cache
_pool = ThreadPoolExecutor(os.cpu_count())  # NumPy, scipy.fft and ndimage release the GIL in these loops


def parallel_rows(n, fn, rows=ROWS):
    """Run fn(a, b) over row chunks [a, b) of n rows on the thread pool."""
    list(_pool.map(lambda a: fn(a, min(a + rows, n)), range(0, n, rows)))


def _backend(a):
    """(array module, ndimage module) for a NumPy array or, with the optional `gpu` extra, a CuPy array."""
    if type(a).__module__.startswith("cupy"):
        import cupy
        import cupyx.scipy.ndimage

        return cupy, cupyx.scipy.ndimage
    return np, ndimage


@functools.cache
def _gpu_fold():
    """One GPU thread per output sample sums its 8 tap-weighted inputs, in the same order as the CPU
    loop, instead of 8 full-array passes."""
    import cupy

    return cupy.ElementwiseKernel(
        "raw complex64 x, raw float32 h, int32 m, int32 taps", "complex64 y",
        "complex<float> s = 0; int k = i % m;"
        "for (int p = 0; p < taps; p++) s += x[i + p * m] * h[p * m + k];"
        "y = s;", "pfb_fold")


def prototype(m=N_CH, taps=TAPS):
    """Lowpass prototype, cutoff at half a channel, scaled so white noise keeps unit power per channel."""
    h = signal.firwin(m * taps, 1.0 / m, window=("kaiser", 7.0))
    return h / np.sqrt(np.sum(h**2))


def channelize(x, m=N_CH, taps=TAPS, h=None):
    """Critically sampled polyphase filter bank (weighted overlap-add form).

    Returns Y with shape (frames, m); column k is the channel centred at (k - m/2) * fs/m
    (fftshifted, so column m/2 is DC). Output rate per channel is fs/m.
    """
    h = prototype(m, taps) if h is None else h
    xp, _ = _backend(x)
    if xp is not np:  # GPU: the whole capture at once, cuFFT in single precision
        x = x.astype(xp.complex64, copy=False)
        n_out = len(x) // m - taps + 1
        acc = _gpu_fold()(x, xp.asarray(h, xp.float32), m, taps, size=max(n_out, 0) * m).reshape(-1, m)
        return xp.fft.fftshift(xp.fft.fft(acc, axis=1), axes=1)
    blocks = np.asarray(x, np.complex64)[: len(x) // m * m].reshape(-1, m)
    n_out = len(blocks) - taps + 1
    hb = h.reshape(taps, m).astype(np.float32)
    y = np.empty((max(n_out, 0), m), np.complex64)

    def chunk(a, b):  # fold (sum of tap-weighted blocks), FFT and fftshift one cache-sized chunk
        acc = blocks[a:b] * hb[0]
        for p in range(1, taps):
            acc += blocks[a + p : b + p] * hb[p]
        f = scipy.fft.fft(acc, axis=1, overwrite_x=True)
        y[a:b, : m // 2], y[a:b, m // 2 :] = f[:, m // 2 :], f[:, : m // 2]

    parallel_rows(n_out, chunk)
    return y


def channel_freqs(fc, fs, m=N_CH):
    return fc + (np.arange(m) - m // 2) * fs / m


@dataclass
class Detection:
    start_s: float
    stop_s: float
    freq_hz: float  # centre of the occupied channels
    bw_hz: float  # occupied channels x channel width
    snr_db: float  # mean power over noise floor, in occupied cells
    sweep: float  # std of the per-frame peak channel, in channels: high for chirps


def detect(y, fs, fc, avg=8, pfa=1e-6, pfa_grow=1e-4, nbhd=33, min_frames=2, merge_gap=2):
    """Order-statistic CFAR over frequency with hysteresis, then connected-component burst extraction.

    Power is averaged over `avg` channel samples (64 us at 32 MS/s). Noise floor per cell is the median
    of `nbhd` neighbouring channels in the same frame, so it tracks band ripple and survives a few
    occupied channels. The threshold factor gives `pfa` per cell for Gamma(avg)-distributed noise.
    """
    xp, nd = _backend(y)  # y on the GPU: the per-cell work runs there, only blob extraction on the CPU
    m = y.shape[1]
    if len(y) < avg:
        return []
    p = xp.abs(y[: len(y) // avg * avg]) ** 2
    p = p.reshape(-1, avg, m).mean(axis=1)
    if xp is np:
        floor = np.empty_like(p)

        def med(a, b):
            floor[a:b] = ndimage.median_filter(p[a:b], size=(1, nbhd), mode="wrap")

        parallel_rows(len(p), med)
    else:
        floor = nd.median_filter(p, size=(1, nbhd), mode="wrap")
    g = stats.gamma(avg, scale=1.0 / avg)
    ratio = p / floor
    seed = ratio > g.isf(pfa) / g.median()
    # Hysteresis: grow each seed through cells above a much lower threshold, so a weak burst that
    # flickers around the high threshold is extracted whole instead of as dozens of fragments.
    k3 = xp.ones((3, 3), bool)
    hit = nd.binary_closing(ratio > g.isf(pfa_grow) / g.median(), structure=k3)
    lab, n = nd.label(hit, structure=k3)
    keep = xp.zeros(int(n) + 1, bool)
    keep[xp.unique(lab[seed & hit])] = True
    keep[0] = False
    hit = keep[lab]
    lab, _ = nd.label(hit, structure=k3)
    if xp is not np:
        p, floor, hit, lab = (a.get() for a in (p, floor, hit, lab))
    # A slow chirp's wrap from top to bottom of its band splits it into one blob per symbol:
    # merge blobs whose channel ranges overlap and whose time gap is <= merge_gap frames.
    boxes = sorted([s[0].start, s[0].stop, s[1].start, s[1].stop] for s in ndimage.find_objects(lab))
    while True:  # repeat until stable so a box that bridges two others joins them both
        merged = []
        for b in boxes:
            for mb in reversed(merged[-64:]):  # shortcut: only recent boxes checked; fine below ~64 concurrent bursts
                if b[0] - mb[1] <= merge_gap and b[2] <= mb[3] and mb[2] <= b[3]:  # overlapping or adjacent channels
                    mb[0], mb[1] = min(mb[0], b[0]), max(mb[1], b[1])
                    mb[2], mb[3] = min(mb[2], b[2]), max(mb[3], b[3])
                    break
            else:
                merged.append(b)
        if len(merged) == len(boxes):
            break
        boxes = sorted(merged)
    frame_s, ch_hz = avg * m / fs, fs / m
    delay_s = (TAPS - 1) / 2 * m / fs  # PFB group delay: output frame n describes input centred 3.5 blocks later
    freqs = channel_freqs(fc, fs, m)
    dets = []
    for t0, t1, k0, k1 in merged:
        if t1 - t0 < min_frames:
            continue
        on = hit[t0:t1, k0:k1]
        snr = (p[t0:t1, k0:k1] / floor[t0:t1, k0:k1])[on].mean() - 1
        peaks = (p[t0:t1, k0:k1].argmax(axis=1) + k0).astype(float)
        # Bandwidth: channels whose burst-average excess power is within 6 dB of the strongest one.
        # The blob itself is wider: hysteresis growth picks up filter-edge leakage in neighbouring channels.
        prof = np.maximum((p[t0:t1, k0:k1] - floor[t0:t1, k0:k1]).mean(axis=0), 0)
        occ = np.flatnonzero(prof >= prof.max() / 4) + k0
        dets.append(Detection(t0 * frame_s + delay_s, t1 * frame_s + delay_s, float((freqs[occ[0]] + freqs[occ[-1]]) / 2),
                              (occ[-1] - occ[0] + 1) * ch_hz, float(10 * np.log10(max(snr, 1e-3))),
                              float(peaks.std())))
    return dets
