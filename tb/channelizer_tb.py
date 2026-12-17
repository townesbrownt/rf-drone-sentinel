"""cocotb testbench: pfb_channelizer.sv must equal sentinel.fixed.channelize_fx bit for bit."""

import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge

from sentinel.fixed import FxConfig, channelize_fx, quantize_input
from sentinel.sim import ElrsLink, LoRaWanNode, render

M, CFG = 256, FxConfig()


def to_signed(v, bits):
    v = int(v)
    return v - (1 << bits) if v & (1 << (bits - 1)) else v


async def run(dut, i, q, gap_prob, seed, junk=0):
    """Drive i/q (plus 3 zero blocks to flush the pipeline), return output frames as (frames, 256) complex ints.
    junk > 0 first streams that many random samples and then resets with tvalid still high (reset mid-block)."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.rst.value = 1
    dut.s_axis_tvalid.value = 0
    for _ in range(3):
        await RisingEdge(dut.clk)
    dut.rst.value = 0
    rng = np.random.default_rng(seed)
    if junk:
        dut.s_axis_tvalid.value = 1
        for v in rng.integers(0, 1 << 24, junk):
            dut.s_axis_tdata.value = int(v)
            await RisingEdge(dut.clk)
        dut.rst.value = 1
        for _ in range(2):
            await RisingEdge(dut.clk)
        dut.rst.value = 0
        dut.s_axis_tvalid.value = 0
    out = []

    async def collect():
        while True:
            await RisingEdge(dut.clk)
            if dut.m_axis_tvalid.value:
                d = int(dut.m_axis_tdata.value)
                out.append((int(dut.m_axis_tuser.value), int(dut.m_axis_tlast.value),
                            to_signed(d & 0x3FFFF, 18), to_signed(d >> 18, 18)))

    cocotb.start_soon(collect())
    pad = np.zeros(3 * M, np.int64)
    for a, b in zip(np.r_[i, pad], np.r_[q, pad]):
        while rng.random() < gap_prob:  # idle cycles between samples, like a 32 MS/s stream on a faster clock
            dut.s_axis_tvalid.value = 0
            await RisingEdge(dut.clk)
        dut.s_axis_tvalid.value = 1
        dut.s_axis_tdata.value = ((int(b) & 0xFFF) << 12) | (int(a) & 0xFFF)
        await RisingEdge(dut.clk)
    dut.s_axis_tvalid.value = 0
    for _ in range(50):
        await RisingEdge(dut.clk)

    n = len(out) // M
    ks = np.array([o[0] for o in out[: n * M]]).reshape(n, M)
    assert np.all(ks == np.arange(M)), "channel index must count 0..255 in every frame"
    assert all(o[1] == (o[0] == M - 1) for o in out), "tlast only on channel 255"
    return np.array([o[2] + 1j * o[3] for o in out[: n * M]]).reshape(n, M)


def check(got, i, q):
    yi, yq = channelize_fx(i, q, CFG)
    want = yi + 1j * yq
    frames = len(want)
    assert len(got) >= frames, f"RTL produced {len(got)} frames, model {frames}"
    bad = np.argwhere(got[:frames] != want)
    assert len(bad) == 0, f"{len(bad)} mismatches, first at frame/channel {bad[0]}: rtl {got[tuple(bad[0])]} model {want[tuple(bad[0])]}"
    return frames


@cocotb.test()
async def scene_matches_model(dut):
    """A drone and a LoRaWAN node at realistic ADC levels, with random idle cycles."""
    iq, _ = render([ElrsLink(snr_db=20), LoRaWanNode(snr_db=20, mean_interval_s=1e-4)], 14 * M / 32e6, seed=1)
    i, q = quantize_input(iq, CFG)
    frames = check(await run(dut, i, q, gap_prob=0.3, seed=1), i, q)
    dut._log.info(f"{frames} frames x 256 channels bit-exact")


@cocotb.test()
async def full_scale_random_matches_model(dut):
    """Full-scale random input and a long DC run at the rails: rounding corner cases at maximum signal.
    (Saturation cannot be reached by any 12-bit input; tests/test_fixed.py proves the bound.)"""
    rng = np.random.default_rng(7)
    i, q = rng.integers(-2048, 2048, 12 * M), rng.integers(-2048, 2048, 12 * M)
    i[: 4 * M] = 2047  # long DC run: the DC channel saturates
    q[: 4 * M] = -2048
    frames = check(await run(dut, i, q, gap_prob=0.0, seed=2), i, q)
    dut._log.info(f"{frames} frames x 256 channels bit-exact")


@cocotb.test()
async def reset_mid_block_matches_model(dut):
    """Reset 3.5 blocks into a stream with tvalid high: history, counters and FFT FIFOs must start clean."""
    iq, _ = render([ElrsLink(snr_db=20)], 10 * M / 32e6, seed=3)
    i, q = quantize_input(iq, CFG)
    frames = check(await run(dut, i, q, gap_prob=0.1, seed=3, junk=3 * M + M // 2), i, q)
    dut._log.info(f"{frames} frames x 256 channels bit-exact after a mid-block reset")
