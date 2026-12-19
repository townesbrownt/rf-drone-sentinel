import numpy as np

from sentinel.classify import FEATURES, alerts, features, gated, rules, tracked, truth
from sentinel.dsp import Detection, channelize, detect
from sentinel.sim import ElrsLink, ZWaveNode, render


def _det(t, f, dur=4e-3, bw=500e3):
    return Detection(t, t + dur, f, bw, 10.0, 1.0)


def test_regular_hopper_features_and_rule():
    # 20 bursts, 5 ms clock, new channel every 4 bursts: the ELRS pattern
    dets = [_det(i * 5e-3, 903.5e6 + 0.6e6 * (7 * (i // 4) % 40)) for i in range(20)]
    x = features(dets)
    col = dict(zip(FEATURES, x[-1]))
    assert col["n_similar"] == 20 and col["n_channels"] == 5 and col["cadence_score"] == 1.0
    assert rules(x)[-1] == "elrs"


def test_fixed_channel_narrow_bursts_are_not_drones():
    rng = np.random.default_rng(0)
    dets = [_det(t, 916.0e6, dur=5e-3, bw=125e3) for t in np.sort(rng.uniform(0, 0.1, 10))]
    x = features(dets)
    assert set(rules(x)) == {"other"}
    assert x[-1, FEATURES.index("near_zwave")] == 1


def test_alert_needs_several_bursts_on_several_channels():
    one_ch = [_det(i * 5e-3, 915.5e6) for i in range(10)]
    assert alerts(one_ch, [True] * 10) == []
    hop = [_det(i * 5e-3, 903.5e6 + 0.6e6 * i) for i in range(3)]
    assert alerts(hop, [True, True, True]) == [hop[2].stop_s]
    assert alerts(hop, [True, False, True]) == []


def test_end_to_end_elrs_is_flagged_and_zwave_is_not():
    iq, labels = render([ElrsLink(snr_db=12), ZWaveNode(snr_db=12, mean_interval_s=0.02)], 0.15, seed=3)
    dets = sorted(detect(channelize(iq), 32e6, 915e6), key=lambda d: d.start_s)
    y, p = truth(dets, labels), rules(features(dets))
    warm = np.array([d.start_s > 0.05 for d in dets])  # causal features need ~3 hops of history
    assert np.mean(p[(y == "elrs") & warm] == "elrs") > 0.9
    assert np.all(p[y == "zwave"] == "other")


def test_clock_gate_passes_interleaved_drones_and_blocks_random_traffic():
    # two same-rate hoppers offset by 2.5 ms: cadence over the mix is irregular, each burst's own clock is not
    a = [_det(i * 5e-3, 903.5e6 + 0.6e6 * (7 * (i // 4) % 40)) for i in range(20)]
    b = [_det(2.5e-3 + i * 5e-3, 904.1e6 + 0.6e6 * (11 * (i // 4) % 39)) for i in range(20)]
    dets = sorted(a + b, key=lambda d: d.start_s)
    x = features(dets)
    assert x[-1, FEATURES.index("clock_count")] >= 2
    assert gated(["elrs"] * len(dets), x)[-1] == "elrs"
    rng = np.random.default_rng(1)
    rand = [_det(t, 903e6 + 0.4e6 * rng.integers(60)) for t in np.sort(rng.uniform(0, 0.2, 30))]
    xr = features(rand)
    assert np.mean(gated(["elrs"] * len(rand), xr) == "elrs") < 0.3


def test_tracker_finds_interleaved_links_and_ignores_random_traffic():
    toa = 4.38e-3  # 200 Hz LoRa packet
    a = [_det(i * 5e-3, 903.5e6 + 0.6e6 * (7 * (i // 4) % 40), dur=toa) for i in range(40)]
    b = [_det(2.5e-3 + i * 5e-3, 904.1e6 + 0.6e6 * (11 * (i // 4) % 39), dur=toa) for i in range(40)]
    rng = np.random.default_rng(1)
    # worst-case confuser: right length and width, random times and channels
    rand = [_det(t, 903.5e6 + 0.6e6 * rng.integers(40), dur=toa) for t in np.sort(rng.uniform(0, 2.0, 400))]
    both = sorted(a + b, key=lambda d: d.start_s)
    p = tracked(both)
    assert np.all(p[20:] == "elrs") and p[0] == "other"
    assert np.mean(tracked(rand) == "elrs") < 0.005
    one_channel = [_det(i * 5e-3, 915.5e6, dur=toa) for i in range(40)]
    assert set(tracked(one_channel)) == {"other"}
    assert len(tracked([])) == 0


def test_tracker_is_causal():
    dets = [_det(i * 5e-3, 903.5e6 + 0.6e6 * (7 * (i // 4) % 40), dur=4.38e-3) for i in range(30)]
    assert list(tracked(dets)[:15]) == list(tracked(dets[:15]))
