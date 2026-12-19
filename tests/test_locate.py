"""TDOA localization (simulation): correlation timing, solver, end-to-end fixes, tracking and pairing."""

import numpy as np
import pytest

from sentinel.locate import (C, FS, Link, Loop, Pilot, benchmark, horizontal_errors, inside_95, measure_tdoa,
                             ring_sensors, rms_bandwidth, simulate_fixes, snippets, solve, timing_sigma, track,
                             track_truth)
from sentinel.sim import ElrsLink


def _burst(mode="lora200", seed=0):
    rng = np.random.default_rng(seed)
    _, wave_fn = ElrsLink(mode=mode, seed=1).bursts(0.01, rng)[0]
    return wave_fn(FS, rng)


def test_solver_is_exact_on_noiseless_differences():
    S = np.array([s.pos for s in ring_sensors(5)])
    rng = np.random.default_rng(3)
    for _ in range(10):
        p = np.r_[rng.uniform(-1000, 1000, 2), rng.uniform(0, 200)]
        r = np.linalg.norm(S - p, axis=1)
        tdoa = (r - r[2]) / C
        est, cov = solve(S, 2, tdoa, np.full(5, 1e-9))
        assert np.linalg.norm(est[:2] - p[:2]) < 0.05
        assert cov.shape == (3, 3)


def test_solver_needs_four_sensors():
    S = np.array([s.pos for s in ring_sensors(3)])
    assert solve(S, 0, np.zeros(3), np.full(3, 1e-9)) == (None, None)


def test_correlation_recovers_sub_sample_delays():
    """Delays are fractions of the 500 ns sample; at 40 dB each must come back within 0.5 ns (15 cm)."""
    wave = _burst()
    delays = np.array([0.0, 123.4e-9, 2.71e-6, 5.05e-6])
    x, nv = snippets(wave, delays, np.full(4, 40.0), np.random.default_rng(0))
    ref, tdoa, _ = measure_tdoa(x, nv, 10e-6)
    assert np.allclose(tdoa, delays - delays[ref], atol=0.5e-9)


def test_timing_error_matches_its_prediction():
    """The solver weights each sensor by timing_sigma (Cramer-Rao bound). The measured spread of the
    correlation estimate at 5 dB must agree with it within a factor of 1.5, or the weights are wrong."""
    wave = _burst()
    rng = np.random.default_rng(1)
    err = []
    for _ in range(60):
        x, nv = snippets(wave, [0.0, 1e-6], [5.0, 5.0], rng)
        ref, tdoa, _ = measure_tdoa(x, nv, 10e-6)
        err.append(tdoa[1 - ref] - (1e-6 if ref == 0 else -1e-6))
    pred = np.sqrt(2) * timing_sigma(10 ** 0.5, len(wave), rms_bandwidth(wave), 0.0)  # two noisy sensors
    assert 1 / 1.5 < np.std(err) / pred < 1.5


@pytest.fixture(scope="module")
def bench():
    sensors, links = benchmark()
    fixes = simulate_fixes(links, sensors, 5.0, seed=4)
    return links, fixes, track(fixes)


def test_fixes_are_accurate_and_their_uncertainty_is_honest(bench):
    _, fixes, _ = bench
    assert np.median(horizontal_errors(fixes, "pilot")) < 15
    assert np.median(horizontal_errors(fixes, "drone")) < 25
    assert 0.85 < inside_95(fixes) <= 1.0


def test_tracks_label_and_pair_pilots_with_their_drones(bench):
    links, _, tracks = bench
    assert len(tracks) == 4
    by_id = {tr.id: tr for tr in tracks}
    for tr in tracks:
        link, role = track_truth(tr)
        assert tr.role == role
        assert track_truth(by_id[tr.partner])[0] == link
    pilot = next(tr for tr in tracks if track_truth(tr) == ("elrs0", "pilot"))
    assert np.linalg.norm(pilot.x[:2] - links[0].pilot.pos[:2]) < 5


def test_pilot_out_of_range_is_not_located():
    """A 100 mW handset 5 km outside the ring reaches fewer than 4 sensors, so it gets no fix (no guessing)."""
    link = Link(ElrsLink("elrs0", "lora200", seed=11), Pilot(np.array([5000.0, 0.0, 1.5])),
                Loop(np.array([0.0, 0.0])))
    fixes = simulate_fixes([link], ring_sensors(5), 0.5, seed=2)
    assert not [f for f in fixes if f.truth_role == "pilot"]


def test_blocked_paths_bias_the_pilot_fix():
    """Late first arrivals (non-line-of-sight) must hurt, and averaging must not remove the damage: the
    mean offset of a standing pilot's fixes grows. How much depends on which sensors are blocked (equal
    extra delays cancel in a difference), so average over four draws."""
    sensors, links = benchmark()

    def bias(nlos_ns, seed):
        fx = [f for f in simulate_fixes(links[:1], sensors, 0.25, nlos_ns=nlos_ns, seed=seed) if f.truth_role == "pilot"]
        return np.linalg.norm(np.mean([f.pos[:2] - f.truth[:2] for f in fx], axis=0))

    seeds = (1, 5, 6, 7)
    assert np.mean([bias(100, s) for s in seeds]) > 5 * np.mean([bias(0, s) for s in seeds])


def test_measured_snr_feeds_an_accurate_timing_prediction():
    """The path simulate_fixes uses: SNR estimated from the snippets themselves, then timing_sigma."""
    wave = _burst()
    rng = np.random.default_rng(2)
    err, snrs = [], []
    for _ in range(60):
        x, nv = snippets(wave, [0.0, 1e-6], [10.0, 10.0], rng)
        ref, tdoa, snr_hat = measure_tdoa(x, nv, 10e-6)
        err.append(tdoa[1 - ref] - (1e-6 if ref == 0 else -1e-6))
        snrs.append(snr_hat)
    assert np.allclose(np.median(snrs, axis=0), 10.0, rtol=0.1)
    pred = np.sqrt(2) * timing_sigma(np.median(snrs), len(wave), rms_bandwidth(wave), 0.0)
    assert 1 / 1.5 < np.std(err) / pred < 1.5
