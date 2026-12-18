import numpy as np
import pytest

from sentinel.dsp import channel_freqs, channelize, detect
from sentinel.metrics import match, overlaps
from sentinel.sim import ElrsLink, LoRaWanNode, render

FS, FC = 32e6, 915e6


def test_tone_lands_in_its_channel_with_high_rejection():
    t = np.arange(1 << 18) / FS
    k = 37
    y = channelize(np.exp(2j * np.pi * k * FS / 256 * t).astype(np.complex64))
    pw = (np.abs(y) ** 2).mean(axis=0)
    assert pw.argmax() == 128 + k
    assert channel_freqs(FC, FS)[128 + k] == pytest.approx(FC + k * FS / 256)
    far = np.delete(pw, [127 + k, 128 + k, 129 + k]).max()
    assert 10 * np.log10(far / pw.max()) < -80


def test_white_noise_keeps_unit_power_per_channel():
    rng = np.random.default_rng(0)
    x = ((rng.standard_normal(1 << 20) + 1j * rng.standard_normal(1 << 20)) / np.sqrt(2)).astype(np.complex64)
    assert (np.abs(channelize(x)) ** 2).mean() == pytest.approx(1.0, rel=0.02)


def test_noise_only_gives_almost_no_detections():
    iq, _ = render([], 0.25, seed=5)
    assert len(detect(channelize(iq), FS, FC)) <= 2


@pytest.mark.parametrize("mode", ["lora200", "fsk1000", "lora25"])
def test_elrs_bursts_detected_with_correct_extent(mode):
    iq, labels = render([ElrsLink(mode=mode, snr_db=10)], 0.1, seed=6)
    dets = detect(channelize(iq), FS, FC)
    hit, matched = match(dets, labels)
    assert hit.mean() >= 0.95 and matched.all()
    d = dets[len(dets) // 2]
    lab = next(lab for lab in labels if overlaps(d, lab))
    assert abs(d.freq_hz - lab.freq_hz) <= 125e3
    assert abs((d.stop_s - d.start_s) - (lab.stop_s - lab.start_s)) <= 3 * 64e-6


def test_bandwidth_separates_lorawan_from_elrs():
    iq, labels = render([LoRaWanNode(mean_interval_s=0.3, snr_db=10)], 1.0, seed=7)  # sparse: no overlapping uplinks
    dets = detect(channelize(iq), FS, FC)
    assert dets and np.median([d.bw_hz for d in dets]) <= 250e3  # overlapping uplinks can merge
    iq, _ = render([ElrsLink(snr_db=10)], 0.05, seed=7)
    assert np.median([d.bw_hz for d in detect(channelize(iq), FS, FC)]) >= 375e3


def test_gpu_path_finds_the_same_bursts():
    cp = pytest.importorskip("cupy")  # optional `gpu` extra; CI runs the CPU path only
    if not cp.cuda.is_available():
        pytest.skip("no CUDA GPU")
    iq, _ = render([ElrsLink(snr_db=10)], 0.05, seed=3)
    a = detect(channelize(iq), 32e6, 915e6)
    b = detect(channelize(cp.asarray(iq)), 32e6, 915e6)
    assert np.allclose(channelize(cp.asarray(iq)).get(), channelize(iq), atol=1e-5)
    assert [(d.start_s, d.stop_s, d.freq_hz, d.bw_hz) for d in a] == [(d.start_s, d.stop_s, d.freq_hz, d.bw_hz) for d in b]


@pytest.mark.parametrize("n", [0, 1000, 256 * 10])
def test_capture_too_short_for_one_frame_gives_no_detections(n):
    assert detect(channelize(np.zeros(n, np.complex64)), 32e6, 915e6) == []
