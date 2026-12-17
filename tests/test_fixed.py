import numpy as np
import pytest

from sentinel.dsp import channelize
from sentinel.fixed import FxConfig, channelize_fx, fft_dif, quantize_input, to_float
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


def test_outputs_stay_inside_word_width_even_with_overload():
    cfg = FxConfig(b_in=8, b_fir=12, b_fft=12)
    x = (np.ones(4096) * 1e4).astype(np.complex64)  # DC far above ADC full scale: clips, must not wrap
    i, q = quantize_input(x, cfg)
    assert i.max() == 127
    yi, yq = channelize_fx(i, q, cfg)
    assert yi.max() < 2**11 and yi.min() >= -2**11
