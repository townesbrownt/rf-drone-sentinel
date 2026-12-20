"""Bit-exact integer model of the detector that follows the channelizer: the specification for rtl/drone_detector.sv.

Same job as dsp.detect + classify.tracked + classify.alerts, rebuilt so that it streams: one pass over the
frames, bounded memory, no look-ahead. Frames here are averaged frames: 8 channelizer frames = 64 us at 32 MS/s.

  cells()   channelizer output -> averaged power codes -> median-of-33 noise floor -> grow / seed decisions
  bursts()  decisions -> bursts (start, length, channel span), with a fixed pool of burst slots
  track()   bursts -> drone / not drone, by testing each against the ELRS packet clocks
  alerts()  drone bursts -> link alert
"""

from collections import deque
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from scipy import ndimage, stats

from .classify import BW_HZ, CONTEXT_S, MIN_EVIDENCE
from .dsp import N_CH, TAPS, Detection, parallel_rows
from .sim import ELRS_MODES

AVG = 8  # channelizer frames per averaged frame
MANT = 10  # mantissa bits of a power code: 0.2 % steps, 39-bit sums in 15 bits
NBHD = 33  # channels in the noise-floor median
THR_FRAC = 8  # fraction bits of the threshold constants
SLOTS = 32  # bursts tracked at once
GAP = 3  # a burst ends after more than GAP frames without a hit (shortest gap between ELRS packets: 5)
MAX_LEN = 1024  # longer signals (RFID carriers) are cut into 65 ms pieces; no ELRS packet exceeds 30 ms
MIN_LEN = 2
STEADY = 100  # a channel on for about this many frames (6.4 ms) is a carrier or slow narrowband signal: mask it
DECAY = 8  # how fast the on-counter falls: drone packets sweep or hop, so no channel of theirs stays on
FRAME_S = AVG * N_CH / 32e6  # 64 us
TICK = 8  # clock ticks per frame: in 8 us ticks every ELRS packet interval is a whole number
TOL = 10  # 80 us, in ticks
HISTORY = 1024  # candidate bursts remembered
MAX_N = 511  # at most this many earlier candidates enter one clock test
MIN_HOP = 5  # half-channels (62.5 kHz): closer than 312.5 kHz counts as the same hop channel
WINDOW = round(CONTEXT_S / FRAME_S)  # 250 ms


def thresholds():
    """(grow, seed) power ratios to the median floor, for per-cell false-alarm rates 1e-4 and 1e-6."""
    g = stats.gamma(AVG, scale=1.0 / AVG)
    return tuple(int(round(g.isf(p) / g.median() * (1 << THR_FRAC))) for p in (1e-4, 1e-6))


@dataclass(frozen=True)
class Mode:
    name: str
    interval: int  # ticks
    len_min: int  # frames
    len_max: int
    window: int  # frames


def modes():
    out = []
    for name, m in ELRS_MODES.items():
        toa, per = m["toa"] / FRAME_S, m["interval"] / FRAME_S
        slack = 0.2e-3 / FRAME_S
        out.append(Mode(name, round(per * TICK), int(np.ceil(toa - slack)), int(toa + slack), max(WINDOW, round(8 * per))))
    return out


WIDTHS = (int(np.ceil(BW_HZ[0] * N_CH / 32e6)), int(BW_HZ[1] * N_CH / 32e6))  # channels: 2..6


@lru_cache(maxsize=4)
def _hit_table(intervals, tol, limit, evidence):
    # isf returns the first k with P(X > k) <= alpha. The RTL tests P(X >= hits), so add one.
    p = (2 * tol + 1) / np.asarray(intervals)[:, None]
    n = np.arange(limit + 1)
    rom = stats.binom.isf(10.0**-evidence, n, p).astype(np.int64) + 1
    rom.setflags(write=False)
    return rom


def min_hits():
    """Independent [mode][n] ROM for callers that edit or serialize the thresholds."""
    return _hit_table(tuple(m.interval for m in modes()), TOL, MAX_N, MIN_EVIDENCE).copy()


def encode(p):
    """Non-negative integer -> {exponent, MANT-bit mantissa}. Monotonic, so codes compare like powers."""
    p = np.asarray(p, np.int64)
    _, nb = np.frexp(p.astype(np.float64))  # exact: p < 2^53
    e = np.maximum(nb - MANT, 0).astype(np.int64)
    return (e << MANT) | (p >> e)


def decode(c):
    return (c & ((1 << MANT) - 1)) << (c >> MANT)


def cells(yi, yq):
    """Return (power, floor, grow, seed), each (frames, 256), in fftshifted channel order."""
    n = len(yi) // AVG
    code = np.empty((n, N_CH), np.int64)
    floor = np.empty_like(code)

    def chunk(a, b):
        p = (yi[a * AVG : b * AVG] ** 2 + yq[a * AVG : b * AVG] ** 2).reshape(-1, AVG, N_CH).sum(axis=1)
        code[a:b] = encode(np.fft.fftshift(p, axes=1))
        floor[a:b] = ndimage.median_filter(code[a:b], size=(1, NBHD), mode="wrap")

    parallel_rows(n, chunk)
    p, f = decode(code), decode(floor)
    grow, seed = thresholds()
    return p, f, (p << THR_FRAC) > f * grow, (p << THR_FRAC) > f * seed


@dataclass
class Burst:
    start: int  # frame
    length: int  # frames
    lo: int  # first and last occupied channel (fftshifted)
    hi: int
    closed: int  # frame in which it was reported
    mode: int = -1
    drone: bool = False


def runs(grow, seed):
    """Occupied channel runs of one frame, bridging single-channel gaps: [(first, last, seeded)]."""
    out = []
    for k in np.flatnonzero(grow).tolist():
        if out and k - out[-1][1] <= 2:
            out[-1][1] = k
            out[-1][2] |= bool(seed[k])
        else:
            out.append([k, k, bool(seed[k])])
    return out


def bursts(p, floor, grow, seed):
    """Follow runs from frame to frame in SLOTS burst slots. Returns (bursts in report order, runs dropped)."""
    slots = [None] * SLOTS  # [k0, k1, first frame, last frame, seeded]
    acc = np.zeros(N_CH, np.int64)  # excess power per channel since its slot covered it
    out, dropped = [], 0
    busy = grow.any(axis=1)
    on = np.zeros(N_CH, np.int64)
    for t in range(len(p)):
        if not busy[t] and not any(slots) and not on.any():
            continue
        # Mask channels that were already steady before this frame, so a packet on top of them stands alone. A
        # neighbour's hit counts too: a slow chirp between two channels alternates, and leakage flickers beside a carrier
        steady = on >= STEADY
        near = grow[t].copy()
        near[1:] |= grow[t, :-1]
        near[:-1] |= grow[t, 1:]
        on = np.where(near, np.minimum(on + 1, STEADY + DECAY), np.maximum(on - DECAY, 0))
        for a, b, s in runs(grow[t] & ~steady, seed[t] & ~steady):
            hit = [i for i, x in enumerate(slots) if x and x[0] <= b + 1 and a <= x[1] + 1]
            if hit:  # the run extends every slot it touches: merge them into the lowest one
                x = slots[hit[0]]
                for i in hit[1:]:
                    y, slots[i] = slots[i], None
                    x[0], x[1], x[2], x[4] = min(x[0], y[0]), max(x[1], y[1]), min(x[2], y[2]), x[4] | y[4]
                x[0], x[1], x[3], x[4] = min(x[0], a), max(x[1], b), t, x[4] | s
            elif None in slots:
                slots[slots.index(None)] = [a, b, t, t, s]
            else:
                dropped += 1
        for i, x in enumerate(slots):
            if x and (t - x[3] > GAP or t - x[2] >= MAX_LEN - 1):
                slots[i] = None
                n = x[3] - x[2] + 1
                prof = acc[x[0] : x[1] + 1]
                if x[4] and n >= MIN_LEN and prof.max() > 0:
                    # Occupied = within 6 dB of the strongest channel: drops filter-edge leakage
                    occ = np.flatnonzero(4 * prof >= prof.max()) + x[0]
                    out.append(Burst(x[2], n, int(occ[0]), int(occ[-1]), t))
        cover = np.zeros(N_CH, bool)
        for x in slots:
            if x:
                cover[x[0] : x[1] + 1] = True
        acc = np.where(cover, acc + np.where(steady, 0, p[t] - floor[t]), 0)
    return out, dropped


def track(bs):
    """Set mode and drone on each burst, in report order. A burst fits at most one mode: their lengths do not overlap."""
    table, rom = modes(), min_hits()
    hist = deque(maxlen=HISTORY)  # (mode, start, phase, centre in half-channels), newest last
    for b in bs:
        fits = [i for i, m in enumerate(table) if m.len_min <= b.length <= m.len_max]
        if not fits or not WIDTHS[0] <= b.hi - b.lo + 1 <= WIDTHS[1]:
            continue
        b.mode = fits[0]
        m = table[b.mode]
        phase, f = b.start * TICK % m.interval, b.lo + b.hi
        n = hits = 0
        hopped = False
        # The required hits never decrease with candidate count. Once we clear the largest
        # possible threshold AND have a hop, older entries cannot reverse the decision.
        sufficient = int(rom[b.mode, min(MAX_N, len(hist))])
        for mode, start, ph, fj in reversed(hist):
            age = b.start - start
            if age > m.window + MAX_LEN or n == MAX_N:
                break  # reports are in closing order, so start times are out of order by less than MAX_LEN
            if mode != b.mode or not 0 <= age <= m.window:
                continue
            n += 1
            d = abs(phase - ph)
            if min(d, m.interval - d) <= TOL and 2 * age * TICK >= m.interval:
                hits += 1
                hopped |= abs(f - fj) >= MIN_HOP
                if hopped and hits >= sufficient:
                    break
        b.drone = bool(n and hits >= rom[b.mode, n] and hopped)
        hist.append((b.mode, b.start, phase, f))
    return bs


def alerts(bs):
    """Frames at which a link alert is raised: a drone burst with 2 or more others in the last 250 ms, at least
    one of them on another channel."""
    out = []
    last = [-WINDOW - 1] * 2  # report frames of the previous two drone bursts
    f_last, t_diff = None, -WINDOW - 1  # channel of the last one, and last time a different channel was seen
    for b in bs:
        if not b.drone:
            continue
        f = b.lo + b.hi
        if f_last is not None and abs(f - f_last) >= MIN_HOP:
            t_diff = last[1]
        if b.closed - last[0] <= WINDOW and b.closed - t_diff <= WINDOW:
            out.append(b.closed)
        last, f_last = [last[1], b.closed], f
    return out


def detect_fx(yi, yq):
    """Channelizer output -> (bursts, alert frames, dropped runs)."""
    bs, dropped = bursts(*cells(yi, yq))
    return track(bs), alerts(bs), dropped


def to_detections(bs, fs=32e6, fc=915e6):
    """Bursts in the float detector's units, for scoring with the same code."""
    delay, ch = (TAPS - 1) / 2 * N_CH / fs, fs / N_CH
    return [Detection(b.start * FRAME_S + delay, (b.start + b.length) * FRAME_S + delay,
                      fc + ((b.lo + b.hi) / 2 - N_CH // 2) * ch, (b.hi - b.lo + 1) * ch, 0.0, 0.0) for b in bs]
