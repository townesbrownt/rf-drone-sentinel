"""The browser demo's detector (docs/try) must give the same integers as the Python specification. Needs Node."""

import base64
import json
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from sentinel import detect_fx as d
from sentinel import display_fx as v
from sentinel.bench import field_scene
from sentinel.fixed import FxConfig, channelize_fx, quantize_input
from sentinel.sim import WIDEBAND, RfidReader, render

if not shutil.which("node"):
    if os.environ.get("CI"):
        pytest.fail("node must be installed in CI", pytrace=False)
    pytest.skip("node not installed", allow_module_level=True)


def node(tmp_path, **job):
    (tmp_path / "job.json").write_text(json.dumps(job))
    r = subprocess.run(["node", str(Path(__file__).with_name("try_check.mjs")), str(tmp_path / "job.json")],
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def fields(b):
    b = b if isinstance(b, dict) else vars(b)
    return tuple(b[k] for k in ("start", "length", "lo", "hi", "closed", "mode", "drone"))


def test_samples_to_picture(tmp_path):
    ems, mp = field_scene(7101, n_drones=2)
    for e in ems:
        e.snr_db += 12  # strong enough to clip the converter now and then
    ems[0].mode, ems[1].mode = "fsk1000", "lora200"
    i, q = quantize_input(render(ems, 0.25, seed=1, multipath=mp, **WIDEBAND)[0], FxConfig())
    for name, x in (("i", i), ("q", q)):
        x[: len(x) // 256 * 256].astype("<i2").tofile(tmp_path / name)
    raw = 400 * 256
    out = node(tmp_path, kind="samples", i=str(tmp_path / "i"), q=str(tmp_path / "q"), raw=raw)
    yi, yq = channelize_fx(i, q, FxConfig())
    n = raw // 256 - 7
    assert np.array_equal(np.array(out["y"]).reshape(n, 2, 256), np.stack([yi[:n], yq[:n]], 1))
    p, f, grow, seed = d.cells(yi, yq)
    n //= 8
    assert np.array_equal(out["cells"], np.hstack([p - f, grow, seed, v.levels(p, f)])[:n])
    bs, dropped = d.bursts(p, f, grow, seed)
    d.track(bs)
    al = d.alerts(bs)
    assert al and sum(b.drone for b in bs) > 50
    assert [fields(b) for b in out["bursts"]] == [fields(b) for b in bs] and out["dropped"] == dropped
    assert [b["closed"] for b in out["bursts"] if b["alert"]] == al
    assert np.array_equal(np.array(out["picture"]).reshape(480, 640), v.picture(v.levels(p, f), bs, out["lit"]))


def test_burst_slots_overload(tmp_path):
    rng = np.random.default_rng(3)
    grow = np.zeros((400, 256), bool)
    for _ in range(1500):
        t, k = rng.integers(400), rng.integers(256)
        grow[t : t + rng.integers(1, 16), k : k + rng.integers(1, 7)] = True
    grow[:, 77] = True  # steady carrier: masked
    grow[90:100] = False  # every slot free, then 64 runs at once
    grow[100:103] = np.arange(256) % 4 < 2
    grow &= rng.random(grow.shape) < 0.9
    seed = grow & (rng.random(grow.shape) < 0.2)
    ex = np.where(grow, rng.integers(0, 1 << 38, grow.shape), -rng.integers(0, 1 << 20, grow.shape))
    out = node(tmp_path, kind="frames", grow=grow.tolist(), seed=seed.tolist(), ex=ex.tolist())
    bs, dropped = d.bursts(ex, np.zeros_like(ex), grow, seed)
    assert dropped and len(bs) > 20 and out["dropped"] == dropped
    assert [fields(b | dict(mode=-1, drone=False)) for b in out["bursts"]] == [fields(b) for b in bs]


def test_tracker_limits(tmp_path):
    rng = np.random.default_rng(5)
    bs = []
    for i, m in enumerate(d.modes()):
        for k in range(12000 * d.TICK // m.interval):
            if rng.random() < 0.4:
                bs.append((round(k * m.interval / d.TICK), m.len_min + 1))
        bs += [(int(t), m.len_min + 1) for t in rng.integers(0, 12000, 2500 if i == 5 else 60)]
    bs = [d.Burst(t, n, k, k + w, t + n + d.GAP) for (t, n), k, w in
          zip(bs, rng.integers(0, 248, len(bs)).tolist(), rng.integers(0, 8, len(bs)).tolist())]
    bs.sort(key=lambda b: b.closed)
    out = node(tmp_path, kind="bursts", bursts=[vars(b) for b in bs])
    d.track(bs)
    assert [(m, k) for m, k, _ in out] == [(b.mode, b.drone) for b in bs]
    assert [b.closed for b, o in zip(bs, out) if o[2]] == d.alerts(bs)
    assert 100 < sum(b.drone for b in bs) < len(bs) - 100


def test_simulated_signals_have_the_stated_strength(tmp_path):
    cfg = FxConfig()
    settings = dict(drones=1, mode="lora50", snr=30, traffic=0, trafficSnr=0, kDb=None, loss=0)

    def iq(**kw):
        o = node(tmp_path, kind="signals", settings=settings, seconds=0.04, seed=4, **kw)
        i, q = (np.frombuffer(base64.b64decode(o[k]), "<i2") / cfg.in_scale for k in "iq")
        return i + 1j * q, o["bursts"]

    x, bursts = iq(noise=False)
    _, f, t, snr = bursts[0]
    a = int(t * 32e6)
    burst = x[a + 1000 : a + 500_000]
    assert 10 * np.log10(np.mean(abs(burst) ** 2) * 32e6 / 500e3) == pytest.approx(snr, abs=0.2)
    spec = abs(np.fft.fft(burst)) ** 2
    inside = abs(np.fft.fftfreq(len(burst), 1 / 32e6) - (f - 915e6)) < 260e3
    assert spec[inside].sum() > 0.95 * spec.sum()  # 500 kHz wide, on its channel
    settings["drones"] = 0
    x, _ = iq(noise=True)
    assert np.mean(abs(x) ** 2) == pytest.approx(1, abs=0.02) and abs(np.mean(x**2)) < 0.02


@pytest.mark.parametrize("change, outcome", [
    (dict(snr=15), "caught"), (dict(snr=-10), "missed"), (dict(drones=0, traffic=2, trafficSnr=40), "quiet")])
def test_round_verdict(tmp_path, change, outcome):
    settings = dict(drones=1, mode="lora200", snr=10, traffic=0, trafficSnr=15, kDb=14, loss=0) | change
    r = node(tmp_path, kind="round", settings=settings, seconds=0.3, seed=9)
    assert not r["falseAlarm"] and (r["caught"] is not None) == (outcome == "caught")
    if outcome == "caught":
        assert 0.01 < r["caught"] < 0.1 and r["found"] > 0.8 * r["packets"] > 40 and not r["wrong"]
    if outcome == "quiet":
        assert not r["packets"] and r["others"] > 10


def test_rfid_reader_stays_in_its_channel(tmp_path):
    js = np.array(node(tmp_path, kind="rfid", seconds=8e-3))
    py = RfidReader(dwell_s=8e-3).bursts(8e-3, None)[0][1](32e6, np.random.default_rng(0)).real
    assert np.mean(js**2) == pytest.approx(1, abs=0.1)

    def outside_db(x):  # power more than 250 kHz from the carrier
        s = abs(np.fft.fft(x)) ** 2
        return 10 * np.log10(s[abs(np.fft.fftfreq(len(x), 1 / 32e6)) > 250e3].sum() / s.sum())

    assert outside_db(js) == pytest.approx(outside_db(py), abs=3)


def test_receiver_health(tmp_path):
    from sentinel.capture import CaptureHealth

    zeros = [0] * 200
    blocks = [(zeros, zeros), (zeros, [1] * 200), ([2047] + zeros[1:], zeros),
              ([2047] + zeros[1:], [-2048] + zeros[1:]), (zeros, [-2048, 2047] + zeros[2:])]
    health = CaptureHealth()
    for i, q in blocks:
        health.push(i, q)
    assert vars(health) == node(tmp_path, kind="health", blocks=blocks) == dict(blocks=5, gaps=1, overload=1)
    with pytest.raises(ValueError):
        health.push([], [])


def test_faults_keep_same_traffic(tmp_path):
    settings = dict(drones=1, mode="lora200", snr=15, traffic=0, trafficSnr=15, kDb=14, loss=0)
    normal, gaps, overload = [node(tmp_path, kind="round", settings=settings | {"receiver": profile},
                                   seconds=0.12, seed=730524, keepPackets=True) for profile in ("normal", "gaps", "overload")]
    assert normal["packets"] and normal["packets"] == gaps["packets"] == overload["packets"]
    assert normal["health"] == dict(blocks=59, gaps=0, overload=0)
    assert gaps["health"]["gaps"] == 9
    assert overload["health"]["overload"] == 59


def test_simulator_mixer():
    subprocess.run(["node", str(Path(__file__).with_name("mix.mjs"))], check=True)


def test_simd_channelizer():
    subprocess.run(["node", str(Path(__file__).with_name("simd.mjs"))], check=True)


def test_buffered_pipeline():
    subprocess.run(["node", str(Path(__file__).with_name("pipeline.mjs"))], check=True)


def test_map_replay():
    subprocess.run(["node", str(Path(__file__).with_name("tracks.mjs"))], check=True)
