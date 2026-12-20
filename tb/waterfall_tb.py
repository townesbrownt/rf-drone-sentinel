"""cocotb testbench for the VGA waterfall: the picture must equal sentinel.display_fx.picture, pixel for pixel."""

import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge

from sentinel import display_fx as v
from sentinel.detect_fx import Burst

SHIFT = 1  # ROW_SHIFT in tests/test_rtl.py
DIV = int(cocotb.top.CE_DIV.value)


async def grab(dut):
    """One whole picture, checking every sync and visible-area edge against standard 640x480 timing on the way."""
    await FallingEdge(dut.vga_vsync)
    out = []
    for _ in range(800 * 525):
        await RisingEdge(dut.clk)
        out.append((int(dut.vga_de.value), int(dut.vga_hsync.value), int(dut.vga_vsync.value), int(dut.vga_rgb.value)))
    de, hs, vs, rgb = np.roll(np.array(out).reshape(525, 800, 4), 490, axis=0).transpose(2, 0, 1)  # vsync starts line 490
    y, x = np.mgrid[:525, :800]
    assert np.array_equal(de, (x < 640) & (y < 480)), "visible area"
    assert np.array_equal(hs, ~((x >= 656) & (x < 752))), "horizontal sync"
    assert np.array_equal(vs, ~((y >= 490) & (y < 492))), "vertical sync"
    return rgb[: v.H, : v.W]


async def feed(dut, lev, bursts):
    """Frames of cells, every other clock like cfar_median; each burst is reported just after its `closed` frame."""
    by_frame = {}
    for b in bursts:
        by_frame.setdefault(b.closed, []).append(b)
    for t, frame in enumerate(lev.tolist()):
        for k, level in enumerate(frame):
            dut.cell_valid.value, dut.cell_k.value, dut.cell_level.value, dut.cell_last.value = 1, k, level, int(k == 255)
            await RisingEdge(dut.clk)
            dut.cell_valid.value = 0
            await RisingEdge(dut.clk)
        for b in by_frame.get(t, []):
            dut.burst_valid.value, dut.burst_drone.value, dut.alert.value = 1, int(b.drone), int(b.mode == 1)
            dut.burst_start.value, dut.burst_len.value = b.start, b.length
            dut.burst_lo.value, dut.burst_hi.value = b.lo, b.hi
            await RisingEdge(dut.clk)
        dut.burst_valid.value = dut.alert.value = 0


def compare(got, want):
    bad = np.argwhere(got != want)
    assert not len(bad), f"{len(bad)} pixels differ, first at (y, x) = {bad[0]}: rtl {got[tuple(bad[0])]:03x} model {want[tuple(bad[0])]:03x}"


@cocotb.test(skip=DIV == 1)
async def pixels_last_four_clocks(dut):
    """The setting used on a board (CE_DIV=4): the first 12 lines after reset, every pixel held for 4 clocks."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.cell_valid.value = dut.burst_valid.value = dut.alert.value = 0
    dut.rst.value = 1
    for _ in range(4):
        await RisingEdge(dut.clk)
    dut.rst.value = 0
    await RisingEdge(dut.vga_de)
    out = []
    for _ in range(12 * 800 * 4):
        await RisingEdge(dut.clk)
        out.append((int(dut.vga_hsync.value), int(dut.vga_rgb.value)))
    hs, rgb = np.array(out).reshape(12, 800, 4, 2).transpose(3, 0, 1, 2)
    assert (rgb == rgb[..., :1]).all() and (hs == hs[..., :1]).all(), "outputs must hold for 4 clocks"
    assert np.array_equal(hs[0, :, 0] == 0, (np.arange(800) >= 656) & (np.arange(800) < 752))
    compare(rgb[:, : v.W, 0], v.picture(np.zeros((0, 256), int), [], False, SHIFT)[:12])


@cocotb.test(skip=DIV != 1)
async def pictures_match_model(dut):
    """The screen empty, part-filled, then after the row memory has wrapped. Bursts arrive 32 at a time, some not drones."""
    rng = np.random.default_rng(1)
    n1, n2 = 150, 560  # 75 rows, then 280: more than the 256 in memory
    lev = rng.integers(0, 16, (n2, 256))
    bs = []
    for t in range(12, n2, 12):
        for _ in range(32):
            ln, lo = int(rng.integers(2, 12)), int(rng.integers(0, 250))
            bs.append(Burst(t - ln, ln, lo, lo + int(rng.integers(0, 6)), t, drone=bool(rng.random() < 0.5)))
    last = [b for b in bs if b.closed < n1][-1]
    last.mode = 1  # raises the alert shown in the first picture
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    for sig in (dut.cell_valid, dut.burst_valid, dut.alert):
        sig.value = 0
    dut.rst.value = 1
    for _ in range(4):
        await RisingEdge(dut.clk)
    dut.rst.value = 0
    compare(await grab(dut), v.picture(lev[:0], [], False, SHIFT))
    await feed(dut, lev[:n1], [b for b in bs if b.closed < n1])
    await grab(dut)  # this one may have started before the last frame arrived
    compare(await grab(dut), v.picture(lev[:n1], [b for b in bs if b.closed < n1], True, SHIFT))
    for b in bs:
        b.closed -= n1
    await feed(dut, lev[n1:], [b for b in bs if b.closed >= 0])
    await grab(dut)
    want = v.picture(lev, bs, True, SHIFT)
    compare(await grab(dut), want)
    # Lamp timeout: empty frames up to 250 ms after the alert, then one more. They scroll the rest, so look at the header.
    closed = max(b.closed for b in bs if b.mode == 1) + n1
    for count, lit in ((v.HOLD - 1 - (n2 - 1 - closed), True), (1, False)):
        dut.cell_last.value = 1
        dut.cell_valid.value = 1
        for _ in range(count):
            await RisingEdge(dut.clk)
        dut.cell_valid.value = 0
        await grab(dut)
        compare((await grab(dut))[: v.Y0], v.picture(lev[:0], [], lit, SHIFT)[: v.Y0])
    dut._log.info(f"3 pictures match, {np.isin(want, v.COPPER).mean():.0%} of the last one is drone-coloured")
