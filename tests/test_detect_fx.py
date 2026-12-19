import numpy as np
import pytest

from sentinel import detect_fx as d
from sentinel.bench import field_scene, scene_emitters
from sentinel.fixed import FxConfig, channelize_fx, quantize_input
from sentinel.metrics import overlaps
from sentinel.sim import ElrsLink, LoRaWanNode, Multipath, RfidReader, render


def test_power_codes_are_monotonic_and_accurate():
    x = np.r_[0:5000, np.arange(1, 1 << 12, 7) << 26, (1 << 39) - 1]
    c = d.encode(np.sort(x))
    assert np.all(np.diff(c) >= 0) and c.max() < (1 << 15) - 1  # all-ones marks an empty sorter entry in the RTL
    assert np.all(np.sort(x) - d.decode(c) <= np.sort(x) / 512)


def test_every_packet_interval_is_whole_ticks_and_lengths_do_not_overlap():
    from sentinel.sim import ELRS_MODES

    for m, e in zip(d.modes(), ELRS_MODES.values()):
        assert np.isclose(m.interval * d.FRAME_S / d.TICK, e["interval"])
    spans = sorted((m.len_min, m.len_max) for m in d.modes())
    assert all(a[1] < b[0] for a, b in zip(spans, spans[1:]))


def _scene(ems, dur, **kw):
    iq, labels = render(ems, dur, seed=4, **kw)
    cfg = FxConfig()
    return d.detect_fx(*channelize_fx(*quantize_input(iq, cfg), cfg)), labels


def test_link_is_found_and_alert_raised():
    (bs, al, dropped), labels = _scene([ElrsLink(snr_db=12), LoRaWanNode(snr_db=12, mean_interval_s=0.02)], 0.15)
    drone = [x for x, b in zip(d.to_detections(bs), bs) if b.drone]
    sent = [b for b in labels if b.kind == "elrs_tx"]
    near = lambda x, b: abs(x.start_s - b.start_s) < 1.5e-4 and overlaps(x, b)  # noqa: E731
    assert np.mean([any(near(x, b) for x in drone) for b in sent if b.start_s > 0.05]) > 0.7  # dense LoRaWAN costs some
    assert all(any(near(x, b) for b in labels if b.kind.startswith("elrs")) for x in drone)
    assert al and not dropped


def test_packet_on_top_of_a_carrier_is_recognised():
    """A steady RFID carrier must not swallow the packets that land on it. (Limit: one in the exact middle of a
    packet, within about 60 kHz, still splits it.)"""
    link = ElrsLink(snr_db=15, seed=2)
    carrier = RfidReader(snr_db=15, dwell_s=1.0)
    ch = link.hop_sequence()[8]  # a channel visited 160-180 ms in, long after the carrier counts as steady
    carrier.bursts_ = carrier.bursts
    f = 903.5e6 + 0.6e6 * ch + 0.2e6  # RFID and ELRS grids differ, so carriers sit off centre

    def on_hop(duration_s, rng):
        (b, w), = carrier.bursts_(duration_s, rng)
        b.freq_hz = f
        return [(b, w)]

    carrier.bursts = on_hop
    (bs, _, _), labels = _scene([link, carrier], 0.2)
    want = [b for b in labels if b.kind == "elrs_tx" and b.channel == ch and b.start_s > 0.05]
    got = [x for x, b in zip(d.to_detections(bs), bs) if b.drone]
    assert want and all(any(abs(x.start_s - b.start_s) < 1.5e-4 and abs(x.freq_hz - f) < 4e5 for x in got) for b in want)


def test_multipath_keeps_average_power_and_fades():
    x = np.ones(1 << 16, np.complex64)
    p = [np.mean(np.abs(Multipath(0.0, 200e-9, seed=s).apply(x, 32e6, 0.0, f)) ** 2)
         for s in range(40) for f in (905e6, 915e6, 925e6)]
    assert 0.8 < np.mean(p) < 1.2 and np.std(p) > 0.3
    q = [np.mean(np.abs(Multipath(20.0, 200e-9, seed=s).apply(x, 32e6, 0.0, 915e6)) ** 2) for s in range(40)]
    assert np.std(q) < 0.2


def test_field_scene_keeps_the_same_base_scene():
    """Clean and field-like conditions must compare the same links, or the difference means nothing."""
    ems, multipath = field_scene(7, 2)
    for a, b in zip(scene_emitters(7, 2), ems):
        assert (a.name, a.cfo_hz) == (b.name, b.cfo_hz)
        if a.name.startswith("elrs"):
            assert (a.mode, a.snr_db, a.seed) == (b.mode, b.snr_db, b.seed) and b.clock_ppm and b.loss
    assert set(multipath) == {e.name for e in ems}
    assert field_scene(7, 2, impair=())[0] == scene_emitters(7, 2)


@pytest.mark.parametrize("mode", ["lora100", "lora50"])
def test_steady_mask_leaves_long_packets_alone(mode, monkeypatch):
    link = ElrsLink(mode=mode, snr_db=25, seed=3)
    (masked, _, _), _ = _scene([link], 0.3)
    monkeypatch.setattr(d, "STEADY", 10**6)
    (unmasked, _, _), _ = _scene([link], 0.3)
    calls = [[(b.start, b.drone) for b in bs] for bs in (masked, unmasked)]  # it may trim a packet by a frame or two
    assert calls[0] == calls[1] and any(b.drone for b in masked)
