"""Two-antenna bearings: geometry, separating handset from drone, and what reflections do."""

import numpy as np
import pytest

from sentinel.bearing import Path, bearing, observe, split
from sentinel.sim import ElrsLink

CLEAR = Path(np.inf)


def look(p, d, dist=300, seconds=4.0, seed=1, paths=(CLEAR, CLEAR), **kw):
    return observe(ElrsLink("a", "lora200", seed=seed), (np.radians(p), dist), lambda t: (np.radians(d), dist), seconds,
                   np.random.default_rng(seed), *paths, **kw)


@pytest.mark.parametrize("deg", [-70, -30, 0, 12.5, 60])
def test_noise_free_bearing_is_exact(deg):
    handset = [k for k in look(deg, 0, seconds=0.5, noise_free=True) if k.role == "elrs_tx"]
    got, agreement = bearing(handset)
    assert np.degrees(got) == pytest.approx(deg, abs=0.13)  # half a grid step
    assert agreement > 0.999


def test_split_finds_the_drone_and_both_bearings():
    handset, drone = split(look(-25, 35), "lora200")
    assert {k.role for k in handset} == {"elrs_tx"} and {k.role for k in drone} == {"elrs_rx"}
    assert np.degrees(bearing(handset)[0]) == pytest.approx(-25, abs=1)
    assert np.degrees(bearing(drone)[0]) == pytest.approx(35, abs=1)


def test_split_reports_nothing_without_telemetry():
    for seed in range(10):
        only = [k for k in look(-25, 35, seed=seed) if k.role == "elrs_tx"]
        assert split(only, "lora200")[1] is None


def test_hopping_averages_out_reflections():
    wide, narrow = [], []
    for seed in range(12):
        ks = [k for k in look(20, 0, seed=seed, paths=(Path(6), CLEAR)) if k.role == "elrs_tx"]
        wide.append(abs(np.degrees(bearing(ks)[0]) - 20))
        narrow.append(abs(np.degrees(bearing([k for k in ks if k.freq_hz == ks[0].freq_hz])[0]) - 20))
    assert np.median(wide) < np.median(narrow) / 2
