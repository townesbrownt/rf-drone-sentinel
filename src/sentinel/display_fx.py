"""Bit-exact integer model of the detector's own screen: the specification for rtl/waterfall_vga.sv.

640x480 VGA, 12-bit colour. The waterfall is 256 channels (2 pixels each) by 200 rows (2 lines each), newest at the
top. A row is the peak of 32 averaged frames (2.05 ms). Cells covered by a drone burst switch from teal to copper.
Two lamps in the header show SCANNING or DRONE LINK; DRONE LINK stays lit for 250 ms after each alert.
"""

from pathlib import Path

import numpy as np

from .detect_fx import MANT, WINDOW, encode
from .dsp import N_CH

ROW_SHIFT = 5  # 2^5 averaged frames per row
W, H = 640, 480
X0, Y0, ROWS = 64, 40, 200  # waterfall's top-left corner, rows shown
LAMP_Y = (8, 32)
LAMP_SCAN, LAMP_DRONE = (376, 472), (480, 576)  # x ranges, multiples of 8
HOLD = WINDOW  # frames the drone lamp stays lit: 250 ms
OVERLAY_HEX = Path(__file__).resolve().parents[2] / "rtl/mem/overlay.hex"

# 4 bits per colour. Waterfall: scripts/theme.py WATERFALL sampled at 16 levels. Copper ramp for drone cells.
TEAL = [0x110, 0x121, 0x122, 0x122, 0x233, 0x243, 0x254, 0x365, 0x476, 0x587, 0x698, 0x7BA, 0x9CB, 0xBDC, 0xDED, 0xFEE]
COPPER = [0x421, 0x521, 0x621, 0x731, 0x831, 0x941, 0xA42, 0xB52, 0xC53, 0xD63, 0xE74, 0xF84, 0xF95, 0xFA6, 0xFB7, 0xFC9]
BG, PANEL, DIM, TEXT, LIT_SCAN, LIT_DRONE = 0x110, 0x221, 0x543, 0xCBA, 0x7BA, 0xF84


def levels(p, f):
    """Power over the noise floor, 0-15 in 1.5 dB steps from 3 dB. Power codes read as approximate logarithms:
    exponent * 512 + mantissa gains 512 for every 3 dB."""
    log = lambda v: (encode(v) >> MANT) * 512 + (encode(v) & ((1 << MANT) - 1))  # noqa: E731
    return np.clip((log(p) - log(f) - 512) >> 8, 0, 15)


def overlay():
    """Text and tick marks for the 40 lines above and 40 below the waterfall, 1 bit per pixel: (80, 640)."""
    words = np.array([int(x, 16) for x in OVERLAY_HEX.read_text().split()], ">u4")
    return np.unpackbits(words.view(np.uint8)).reshape(80, W)


def picture(lev, bs, lit, row_shift=ROW_SHIFT):
    """The screen after frames `lev` (n, 256) and reported bursts `bs`, as (480, 640) 12-bit colours."""
    n, last = len(lev), (len(lev) - 1) >> row_shift
    drone = np.zeros((n, N_CH), bool)
    for b in bs:
        if b.drone:
            r0, r1 = b.start >> row_shift, (b.start + b.length - 1) >> row_shift
            drone[r0 << row_shift : (r1 + 1) << row_shift, b.lo : b.hi + 1] = True
    img = np.full((H, W), BG)
    for r in range(min(ROWS, last + 1)):
        s = slice((last - r) << row_shift, (last - r + 1) << row_shift)
        col = np.where(drone[s].any(0), np.array(COPPER)[lev[s].max(0)], np.array(TEAL)[lev[s].max(0)])
        img[Y0 + 2 * r : Y0 + 2 * r + 2, X0 : X0 + 2 * N_CH] = np.repeat(col, 2)
    img[Y0 + 2 * (last + 1) : Y0 + 2 * ROWS, X0 : X0 + 2 * N_CH] = TEAL[0]  # rows not written since power-up
    text = np.zeros((H, W), bool)
    text[:Y0], text[Y0 + 2 * ROWS :] = np.split(overlay(), 2)
    img[text] = TEXT
    for (a, b), on, colour in ((LAMP_SCAN, not lit, LIT_SCAN), (LAMP_DRONE, lit, LIT_DRONE)):
        box = (slice(*LAMP_Y), slice(a, b))
        img[box] = np.where(text[box], BG if on else DIM, colour if on else PANEL)
    return img
