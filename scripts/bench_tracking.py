"""Reproduce reference timings. Run under scripts/health.py from the repository root."""

import gc
import tracemalloc
from statistics import median
from timeit import repeat
from types import SimpleNamespace

import numpy as np
from scipy import stats

from run_detector import match_calls, same_burst
from sentinel import detect_fx as d


def original():
    rom = np.zeros((len(d.modes()), d.MAX_N + 1), np.int64)
    k = np.arange(d.MAX_N + 2)
    for i, mode in enumerate(d.modes()):
        p = (2 * d.TOL + 1) / mode.interval
        for n in range(d.MAX_N + 1):
            rom[i, n] = k[stats.binom.sf(k - 1, n, p) <= 10.0**-d.MIN_EVIDENCE][0]
    return rom


def original_track(bs, build=original):
    """Set mode and drone on each burst, in report order. A burst fits at most one mode: their lengths do not overlap."""
    table, rom = d.modes(), build()
    hist = []  # (mode, start, phase, centre in half-channels), newest last
    for b in bs:
        fits = [i for i, m in enumerate(table) if m.len_min <= b.length <= m.len_max]
        if not fits or not d.WIDTHS[0] <= b.hi - b.lo + 1 <= d.WIDTHS[1]:
            continue
        b.mode = fits[0]
        m = table[b.mode]
        phase, f = b.start * d.TICK % m.interval, b.lo + b.hi
        n = hits = 0
        hopped = False
        for mode, start, ph, fj in reversed(hist[-d.HISTORY:]):
            age = b.start - start
            if age > m.window + d.MAX_LEN or n == d.MAX_N:
                break  # reports are in closing order, so start times are out of order by less than d.MAX_LEN
            if mode != b.mode or not 0 <= age <= m.window:
                continue
            n += 1
            delta = abs(phase - ph)
            if min(delta, m.interval - delta) <= d.TOL and 2 * age * d.TICK >= m.interval:
                hits += 1
                hopped |= abs(f - fj) >= d.MIN_HOP
        b.drone = bool(n and hits >= rom[b.mode, n] and hopped)
        hist.append((b.mode, b.start, phase, f))
    return bs


def history_peak(fn):
    """Stream widely spaced candidates. No input or output list contributes to the peak."""
    length = d.modes()[0].len_min
    samples = (d.Burst(t, length, 15, 18, t + length + 4) for t in range(0, 20000 * 20000, 20000))
    gc.collect()  # clear CPython's tuple free list for both history runs
    tracemalloc.start()
    try:
        fn(samples)
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def cold():
    d._hit_table.cache_clear()
    return d.min_hits()


def reference(dets, labels):
    return ([any(same_burst(b, p) for p in labels) for b in dets],
            [any(same_burst(b, p) for b in dets) for p in labels])


def timed(fn, n=1):
    return median(repeat(fn, repeat=5, number=n)) * 1000 / n


def report(name, before, after):
    print(f"{name}: {before:.4f} -> {after:.4f} ms ({before/after:.1f}x)")


def main():
    np.testing.assert_array_equal(original(), cold())
    old = timed(original)
    report("min_hits cold", old, timed(cold))
    report("min_hits warm (including copy)", old, timed(d.min_hits, 100))
    # One train of representative, already extracted candidates. No waveform generation or DSP here.
    length = d.modes()[0].len_min

    def candidates():
        return [d.Burst(t, length, k, k + 3, t + length + 4) for t, k in samples]

    samples = [(round(i * d.modes()[0].interval / d.TICK), 40 + (13 * i % 120)) for i in range(200)]
    assert original_track(candidates()) == d.track(candidates())
    report("track (200 candidates, warm)", timed(lambda: original_track(candidates())),
           timed(lambda: d.track(candidates()), 5))
    print("Tracker peak traced bytes, 20000 sparse candidates, warm table:",
          history_peak(lambda stream: original_track(stream, d.min_hits)), "->", history_peak(d.track))

    def packet(t):
        return SimpleNamespace(start_s=t, stop_s=t + 0.002, freq_hz=915e6, bw_hz=500e3)

    labels = [packet(i * 0.005) for i in range(1000)]
    calls = [packet(i * 0.005 + 0.0001) for i in range(1000) if i % 5]
    assert reference(calls, labels) == match_calls(calls, labels)
    report("match (800 calls, 1000 labels)", timed(lambda: reference(calls, labels)), timed(lambda: match_calls(calls, labels)))


if __name__ == "__main__":
    main()
