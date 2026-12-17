import hashlib

import numpy as np
import pytest

from sentinel.dsp import channelize
from sentinel.fixed import (FxConfig, bitrev, channelize_fx, coefficients, fft_dif, quantize_input, rshift_round,
                            to_float, twiddles)
from sentinel.sim import ElrsLink, render

WIDE = FxConfig(b_in=16, b_coef=24, b_fir=30, b_fft=30, b_tw=24, headroom_db=12)


def test_integer_fft_matches_numpy_at_wide_words():
    rng = np.random.default_rng(0)
    re, im = rng.integers(-2**20, 2**20, (4, 256)), rng.integers(-2**20, 2**20, (4, 256))
    yr, yi = fft_dif(re, im, WIDE)
    ref = np.fft.fft(re + 1j * im, axis=1) / 256  # each of the 8 stages scales by 1/2
    assert yr.dtype == np.int64
    assert np.max(np.abs(yr + 1j * yi - ref)) < 4  # a few LSBs of accumulated rounding


def test_wide_fixed_point_matches_float_channelizer():
    iq, _ = render([ElrsLink(snr_db=15)], 0.01, seed=1)
    y = channelize(iq)
    yf = to_float(*channelize_fx(*quantize_input(iq, WIDE), WIDE), WIDE)
    err = np.mean(np.abs(yf - y) ** 2) / np.mean(np.abs(y) ** 2)
    assert 10 * np.log10(err) < -60


def test_default_config_costs_little_snr():
    iq, _ = render([], 0.01, seed=2)
    cfg = FxConfig()
    y = channelize(iq)
    yf = to_float(*channelize_fx(*quantize_input(iq, cfg), cfg), cfg)
    loss_db = 10 * np.log10(1 + np.mean(np.abs(yf - y) ** 2))  # noise floor is 1 per channel
    assert loss_db < 0.1


def test_overload_saturates_on_both_rails_and_both_rails_of_q():
    cfg = FxConfig(b_in=8, b_fir=12, b_fft=12)
    x = np.r_[np.full(2048, 1e4 + 1e4j), np.full(2048, -1e4 - 1e4j)].astype(np.complex64)  # far past full scale
    i, q = quantize_input(x, cfg)
    assert (i.max(), i.min(), q.max(), q.min()) == (127, -128, 127, -128)  # ADC clips, never wraps
    yi, yq = channelize_fx(i, q, cfg)
    for y in (yi, yq):
        assert -(2**11) <= y.min() and y.max() < 2**11


def test_convergent_rounding_ties_to_even_for_negative_numbers():
    x = np.array([-6, -5, -3, -1, 1, 3, 5, 6])  # /2 -> ties at odd values
    assert list(rshift_round(x, 1)) == [-3, -2, -2, 0, 0, 2, 2, 3]
    assert list(rshift_round(np.array([3]), -2)) == [12]


def test_bitrev():
    assert list(bitrev(8)) == [0, 4, 2, 6, 1, 5, 3, 7]


def test_no_gain_error_or_dc_bias_at_realistic_levels():
    # Reviewer finding: with W=1 taken from the ROM and round-half-up, small signals shrank and DC drifted.
    iq, _ = render([], 0.05, seed=4)
    cfg = FxConfig()
    yi, yq = channelize_fx(*quantize_input(iq, cfg), cfg)
    yf, y = to_float(yi, yq, cfg), channelize(iq)
    ratio = (np.abs(yf) ** 2).mean(axis=0) / (np.abs(y) ** 2).mean(axis=0)
    assert np.all(np.abs(10 * np.log10(ratio)) < 0.1)
    assert abs(yi[:, 0].mean()) < 3 * yi[:, 0].std() / np.sqrt(len(yi))


def _h(*arrays):
    return hashlib.sha256(b"".join(np.ascontiguousarray(a, dtype="<i8").tobytes() for a in arrays)).hexdigest()[:16]


def test_golden_vectors_are_frozen():
    """The RTL is checked against these. A change here means the hardware spec changed: update on purpose."""
    cfg = FxConfig()
    hq, fir_shift = coefficients(cfg)
    assert (_h(hq), fir_shift) == ("03e78b04fdc3a8c9", 12)
    assert _h(*twiddles(cfg)) == "c54cfa8b01a64059"
    rng = np.random.default_rng(12345)
    i, q = rng.integers(-2047, 2048, 256 * 12), rng.integers(-2047, 2048, 256 * 12)
    assert _h(*channelize_fx(i, q, cfg)) == "8e7d3b01e1acdac3"


def test_default_config_can_never_saturate_inside_the_channelizer():
    """Worst-case bound, so the RTL's saturation logic is a guard, not a path any 12-bit input reaches.
    Every FFT stage output has complex magnitude <= the largest (|a| + |b|) / 2 of the stage before,
    so stage 1's worst case bounds them all; each component is at most that magnitude."""
    cfg = FxConfig()
    hq, sh = coefficients(cfg)
    lim = 2 ** (cfg.b_fft - 1) - 1
    # FIR: per-branch worst component (input -2048 matched to the coefficient signs), plus rounding
    f = (np.abs(hq).sum(axis=0) * 2 ** (cfg.b_in - 1) >> sh) + 1
    assert f.max() <= lim
    # Stage 1 pairs branch m with m + 128; both components at f give magnitude sqrt(2) * f
    worst = np.sqrt(2) * (f[:128] + f[128:]) / 2 * (1 + 2.0 ** -(cfg.b_tw - 2))  # twiddle ROM rounding
    assert worst.max() < lim
