"""cocotb testbenches for the detector: every burst record and alert must equal sentinel.detect_fx.

Three top levels, chosen by the runner: the whole chain from ADC samples (drone_detector), and the two blocks with
the most state on their own, where hard cases are cheap to reach (burst_extract, clock_tracker).
"""

import copy

import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge

from sentinel import detect_fx as d
from sentinel.display_fx import levels
from sentinel.fixed import FxConfig, channelize_fx, quantize_input
from sentinel.sim import ElrsLink, LoRaWanNode, RfidReader, render

TOP = cocotb.top._name
CFG = FxConfig()


async def start(dut, valid):
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    valid.value = 0
    dut.rst.value = 1
    for _ in range(4):
        await RisingEdge(dut.clk)
    dut.rst.value = 0


def collect(dut, names, valid):
    """Record the named outputs on every clock where `valid` is high."""
    out = []

    async def loop():
        while True:
            await RisingEdge(dut.clk)
            if valid.value == 1:
                out.append(tuple(int(getattr(dut, n).value) for n in names))

    cocotb.start_soon(loop())
    return out


def compare(got, want):
    for n, (a, b) in enumerate(zip(got, want)):
        assert a == b, f"burst {n}: rtl {a} model {b}"
    assert len(got) == len(want), f"rtl reported {len(got)} bursts, model {len(want)}"


def records(bs):
    al = d.alerts(bs)
    n, out = 0, []
    for b in bs:  # alerts carry the report frame of the drone burst that raised them, in order
        hit = b.drone and n < len(al) and al[n] == b.closed
        n += hit
        out.append((b.start, b.length, b.lo, b.hi, b.mode & 7, int(b.drone), int(hit)))
    assert n == len(al)
    return out


# ---------------------------------------------------------------- whole chain


@cocotb.test(skip=TOP != "drone_detector")
async def samples_to_alert_match_model(dut):
    """16 ms of a 1000 Hz ELRS link, a LoRaWAN node and an RFID reader: enough packets to raise an alert. Starts with a
    reset in the middle of a frame of live signal; the second half has random gaps in the input."""
    ems = [ElrsLink("a", "fsk1000", 14, seed=5), LoRaWanNode(snr_db=20, mean_interval_s=3e-3), RfidReader(snr_db=25, seed=3)]
    iq, _ = render(ems, 16e-3, seed=11)
    i, q = quantize_input(iq, CFG)
    bs, al, dropped = d.detect_fx(*channelize_fx(i, q, CFG))
    want = records(bs)
    assert any(b.drone for b in bs) and al and not dropped, "scene must exercise the whole chain"
    words = (((q & 0xFFF) << 12) | (i & 0xFFF)).tolist()
    await start(dut, dut.s_axis_tvalid)
    dut.s_axis_tvalid.value = 1
    for w in words[100_000:150_123]:
        dut.s_axis_tdata.value = w
        await RisingEdge(dut.clk)
    dut.s_axis_tvalid.value = 0
    dut.rst.value = 1
    await RisingEdge(dut.clk)
    dut.rst.value = 0
    await RisingEdge(dut.clk)
    got = collect(dut, ["burst_start", "burst_len", "burst_lo", "burst_hi", "burst_mode", "burst_drone", "alert"], dut.burst_valid)
    screen = collect(dut, ["cell_k", "cell_level", "cell_last"], dut.cell_valid)
    dut.s_axis_tvalid.value = 1
    gap = np.random.default_rng(6).random(len(words)) < 0.1
    gap[: len(words) // 2] = False
    for w, idle in zip(words, gap):
        if idle:
            dut.s_axis_tvalid.value = 0
            await RisingEdge(dut.clk)
            dut.s_axis_tvalid.value = 1
        dut.s_axis_tdata.value = w
        await RisingEdge(dut.clk)
    dut.s_axis_tvalid.value = 0
    for _ in range(4000):
        await RisingEdge(dut.clk)
    # the last averaged frame can still be inside the channelizer pipeline when the samples stop
    last = len(i) // 256 // 8 - 2
    compare(got, want[: len(got)])
    assert len(got) >= sum(b.closed < last for b in bs)
    p, f, *_ = d.cells(*channelize_fx(i, q, CFG))
    want = [(k, int(x), int(k == 255)) for row in levels(p, f) for k, x in enumerate(row)]
    assert len(screen) >= last * 256 and screen == want[: len(screen)], "spectrum cells for the screen"
    assert len({x for _, x, _ in want}) == 16, "scene must use every brightness"
    assert not (dut.overrun.value or dut.fifo_full.value or dut.slots_full.value)
    dut._log.info(f"{len(got)} bursts bit-exact, {sum(g[5] for g in got)} drone, {sum(g[6] for g in got)} alerts")


# ---------------------------------------------------------------- burst extraction


def random_cells(rng, frames):
    """Blobs of random size, duration and power that often touch, plus steady channels and speckle."""
    grow = rng.random((frames, 256)) < 0.002
    for _ in range(frames):
        t, k = rng.integers(frames), rng.integers(256)
        grow[t : t + rng.integers(1, 16), k : k + rng.integers(1, 9)] = True
    grow[:, rng.integers(256, size=3)] = True
    grow &= rng.random(grow.shape) < 0.9
    seed = grow & (rng.random(grow.shape) < 0.2)
    ex = rng.integers(0, 1 << 38, grow.shape) >> rng.integers(0, 30, grow.shape)
    return grow, seed, np.where(grow, ex, -(ex >> 6))


async def extract(dut, grow, seed, ex, gap):
    got = collect(dut, ["out_start", "out_len", "out_lo", "out_hi", "out_closed"], dut.out_valid)
    for t in range(len(grow)):
        for k in range(256):
            dut.in_valid.value = 1
            dut.in_k.value, dut.in_last.value = k, int(k == 255)
            dut.in_grow.value, dut.in_seed.value = int(grow[t, k]), int(seed[t, k])
            dut.in_excess.value = int(ex[t, k])
            await RisingEdge(dut.clk)
            dut.in_valid.value = 0
            await RisingEdge(dut.clk)
        for _ in range(gap):
            await RisingEdge(dut.clk)
    bs, dropped = d.bursts(ex, np.zeros_like(ex), grow, seed)
    assert len(bs) > 0
    compare(got, [(b.start, b.length, b.lo, b.hi, b.closed) for b in bs])
    assert bool(dut.slots_full.value) == bool(dropped)
    assert not dut.overrun.value
    dut._log.info(f"{len(got)} bursts bit-exact, {dropped} runs dropped")


@cocotb.test(skip=TOP != "burst_extract")
async def random_blobs_match_model(dut):
    await start(dut, dut.in_valid)
    await extract(dut, *random_cells(np.random.default_rng(1), 250), gap=1500)


@cocotb.test(skip=TOP != "burst_extract")
async def overload_matches_model(dut):
    """Up to 64 runs for 32 slots, all slots ending in the same frame and merges in between, in a frame period as
    short as one clock per sample allows (2048)."""
    rng = np.random.default_rng(2)
    grow = np.zeros((60, 256), bool)
    for t in range(60):
        if t % 12 < 7:  # 5 silent frames: every slot closes at once
            grow[t, rng.integers(0, 2) + np.arange(0, 252, 4 if t % 24 < 12 else 8)] = True
            grow[t] &= rng.random(256) < 0.9
    seed = grow & (rng.random(grow.shape) < 0.5)
    await start(dut, dut.in_valid)
    await extract(dut, grow, seed, rng.integers(-1000, 1 << 38, grow.shape), gap=2048 - 512)


@cocotb.test(skip=TOP != "burst_extract")
async def longest_burst_is_cut_like_model(dut):
    """A hopping-free signal that dodges the steady mask by flickering: cut at MAX_LEN."""
    grow = np.zeros((1100, 256), bool)
    for t in range(len(grow)):
        grow[t, 100 + (t // 3) % 4] = True
    await start(dut, dut.in_valid)
    await extract(dut, grow, grow, np.where(grow, 1 << 38, 0), gap=400)


# ---------------------------------------------------------------- packet-clock tracker


def random_bursts(rng, n, density):
    """Interleaved links of every mode among random bursts, some shaped exactly like packets."""
    table, out = d.modes(), []
    for m in table:
        t0, per = rng.integers(0, 4000), m.interval / d.TICK
        for k in range(n // len(table)):
            if rng.random() < 0.9:
                lo = int(rng.integers(0, 250))
                out.append(d.Burst(int(t0 + k * per), int(rng.integers(m.len_min, m.len_max + 1)), lo, lo + int(rng.integers(1, 6)), 0))
    for _ in range(n):
        lo, m = int(rng.integers(0, 240)), table[rng.integers(len(table))]
        length = int(rng.integers(m.len_min - 1, m.len_max + 2)) if rng.random() < 0.7 else int(rng.integers(2, 1025))
        out.append(d.Burst(int(rng.integers(0, density)), length, lo, lo + int(rng.integers(0, 12)), 0))
    for b in out:
        b.closed = b.start + b.length + d.GAP
    return sorted(out, key=lambda b: b.closed)


async def track(dut, bs, burst_of=1):
    d.track(bs)
    want = records(bs)
    await start(dut, dut.in_valid)
    got = collect(dut, ["out_start", "out_len", "out_lo", "out_hi", "out_mode", "out_drone", "alert"], dut.out_valid)
    for n, b in enumerate(bs):
        dut.in_valid.value = 1
        dut.in_start.value, dut.in_len.value, dut.in_closed.value = b.start, b.length, b.closed
        dut.in_lo.value, dut.in_hi.value = b.lo, b.hi
        await RisingEdge(dut.clk)
        dut.in_valid.value = 0
        while (n + 1) % burst_of == 0 and len(got) <= n:
            await RisingEdge(dut.clk)
    for _ in range(40000):
        if len(got) == len(want):
            break
        await RisingEdge(dut.clk)
    compare(got, want)
    assert not dut.fifo_full.value
    dut._log.info(f"{len(got)} bursts bit-exact, {sum(w[5] for w in want)} drone, {sum(w[6] for w in want)} alerts")


@cocotb.test(skip=TOP != "clock_tracker")
async def all_modes_among_random_bursts(dut):
    await track(dut, random_bursts(np.random.default_rng(3), 900, 30000))


@cocotb.test(skip=TOP != "clock_tracker")
async def sparse_links_let_alerts_expire(dut):
    """Two slow links with long silences, partly stuck on one channel: the alert window and channel rule decide."""
    rng, bs = np.random.default_rng(5), []
    for m, t0 in ((d.modes()[4], 0), (d.modes()[3], 300)):
        for k in range(400):
            t = t0 + round(k * m.interval / d.TICK)
            if t % 20000 < 9000 and rng.random() < 0.7:
                lo = 100 if t % 40000 < 20000 and rng.random() < 0.8 else int(rng.integers(0, 250))
                bs.append(d.Burst(t, m.len_min + 2, lo, lo + 3, t + m.len_min + 5))
    bs.sort(key=lambda b: b.closed)
    d.track(bs)
    drones = sum(b.drone for b in bs)
    assert 10 < len(d.alerts(bs)) < drones - 10, "test must contain drone bursts that raise no alert"
    await track(dut, bs)


def link_in_noise(rng, mode, span, same_mode, fsk, keep, t0):
    """One link with `keep` of its packets, among random bursts shaped like its own packets and like fsk1000 ones."""
    table = d.modes()
    m, short = table[mode], table[5].len_min + 1
    at = [(round(k * m.interval / d.TICK), m.len_min + 1) for k in range(span * d.TICK // m.interval) if rng.random() < keep]
    at += [(int(t), m.len_min + 1) for t in rng.integers(0, span, same_mode)] + [(int(t), short) for t in rng.integers(0, span, fsk)]
    lo = rng.integers(0, 250, len(at)).tolist()
    return [d.Burst(t0 + t, n, k, k + 3, t0 + t + n + d.GAP) for (t, n), k in zip(at, lo)]


def decisions(bs, **limits):
    old = {k: getattr(d, k) for k in limits}
    vars(d).update(limits)
    out = [b.drone for b in d.track(copy.deepcopy(bs))]
    vars(d).update(old)
    return out


@cocotb.test(skip=TOP != "clock_tracker")
async def dense_history_and_back_to_back_input(dut):
    """Links so deep in look-alike bursts that the 511-candidate and 1024-entry limits decide some of the calls."""
    rng = np.random.default_rng(5)
    bs = link_in_noise(rng, 5, 6000, 1200, 0, 0.4, 0) + link_in_noise(rng, 0, 8000, 200, 3300, 0.25, 12000)
    bs.sort(key=lambda b: b.closed)
    base = decisions(bs)
    assert 0 < sum(base) < len(bs)
    for limit in (dict(HISTORY=1000), dict(HISTORY=1050), dict(MAX_N=500)):
        assert decisions(bs, **limit) != base, f"{limit} must change a decision, or this test proves nothing"
    await track(dut, bs, burst_of=32)
