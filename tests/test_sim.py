import numpy as np
import pytest

from sentinel.sim import (ELRS_MODES, AmiMeter, ElrsLink, LoRaWanNode, RfidReader, ZWaveNode, RTLSDR_SLICE,
                          render)
from sentinel.sim.emitters import ELRS_SYNC_CH
from sentinel.sim.waveforms import lora_freq, to_iq


def test_lora_dechirp_recovers_payload_symbols():
    sf, bw, fs = 7, 125e3, 1e6
    m, n = 2**sf, int(fs * 2**sf / bw)
    payload = [0, 1, 37, 100, 127]
    x = to_iq(lora_freq(sf, bw, fs, payload), fs)
    base = to_iq(lora_freq(sf, bw, fs, [0], preamble=0)[-n:], fs)
    pay = x[-len(payload) * n :].reshape(len(payload), n)
    spec = np.abs(np.fft.fft(pay * np.conj(base), axis=1))
    folded = spec[:, :m] + spec[:, n - m :]  # the wrapped part of each chirp lands m bins lower
    assert list(folded.argmax(axis=1)) == payload


def test_elrs_hop_blocks_are_sync_led_permutations():
    seq = ElrsLink(seed=7).hop_sequence()
    assert len(seq) == 240
    for block in seq.reshape(6, 40):
        assert block[0] == ELRS_SYNC_CH
        assert sorted(block) == list(range(40))


@pytest.mark.parametrize("mode", list(ELRS_MODES))
def test_elrs_cadence_and_dwell(mode):
    m = ELRS_MODES[mode]
    labels = [b for b, _ in ElrsLink(mode=mode).bursts(1.0, np.random.default_rng(0))]
    starts = np.array([b.start_s for b in labels])
    assert np.allclose(np.diff(starts), m["interval"])
    chans = np.array([b.channel for b in labels])
    run_starts = np.flatnonzero(np.diff(chans)) + 1
    assert np.all(np.diff(run_starts) == m["hop"])  # dwell = hop packets per channel
    tlm_idx = [i for i, b in enumerate(labels) if b.kind == "elrs_rx"]
    assert tlm_idx and all(i % m["tlm"] == m["tlm"] - 1 for i in tlm_idx)  # every tlm-th packet slot


@pytest.mark.parametrize("mode", list(ELRS_MODES))
def test_elrs_meets_fcc_occupancy(mode):
    # 15.247(a)(1)(i): >= 250 kHz 20 dB BW -> <= 0.4 s per channel in any 10 s
    labels = [b for b, _ in ElrsLink(mode=mode).bursts(10.0, np.random.default_rng(0))]
    for ch in range(40):
        on = sum(b.stop_s - b.start_s for b in labels if b.channel == ch)
        assert on <= 0.4


@pytest.mark.parametrize("snr_db,mode,fs", [(0.0, "lora100", 4e6), (10.0, "lora100", 4e6),
                                           (10.0, "fsk1000", 32e6), (3.0, "lora200", 32e6)])
def test_snr_calibration(snr_db, mode, fs):
    # In-band power of noise+signal over in-band noise power should be 1 + snr.
    link = ElrsLink(mode=mode, snr_db=snr_db, rx_snr_db=snr_db)
    iq, labels = render([link], 0.05, fs=fs, fc=915e6, seed=3)
    b = labels[0]
    seg = iq[int(b.start_s * fs) : int(b.stop_s * fs)]
    spec = np.abs(np.fft.fft(seg)) ** 2 / len(seg)
    f = np.fft.fftfreq(len(seg), 1 / fs)
    inband = np.abs(f - (b.freq_hz - 915e6)) <= b.bw_hz / 2
    measured = spec[inband].sum() / len(seg)  # mean power per sample inside bw
    expected_noise = b.bw_hz / fs
    got = 10 * np.log10(measured / expected_noise - 1)
    assert got == pytest.approx(snr_db, abs=0.5)


@pytest.mark.parametrize("emitter", [
    ElrsLink(mode="lora200"), ElrsLink(mode="lora25"), ElrsLink(mode="fsk1000"),
    LoRaWanNode(mean_interval_s=0.01), AmiMeter(mean_interval_s=0.01), ZWaveNode(mean_interval_s=0.01),
    RfidReader(dwell_s=0.01),
], ids=lambda e: getattr(e, "mode", type(e).__name__))
def test_burst_energy_stays_in_labelled_bandwidth(emitter):
    # Waveform alone at baseband, so overlapping bursts from the same emitter cannot pollute the check.
    fs, rng = 8e6, np.random.default_rng(1)
    b, wave = emitter.bursts(0.1, rng)[0]
    x = wave(fs, rng)
    spec = np.abs(np.fft.fft(x)) ** 2
    f = np.fft.fftfreq(len(x), 1 / fs)
    assert spec[np.abs(f) <= b.bw_hz / 2].sum() / spec.sum() >= 0.97  # LoRa chirps measure ~97.7%


def test_rtlsdr_slice_drops_out_of_band_bursts():
    iq, labels = render([ElrsLink(), LoRaWanNode(mean_interval_s=0.05)], 1.0, seed=2, **RTLSDR_SLICE)
    assert labels, "some hops should land in the slice"
    assert all(abs(b.freq_hz - 915e6) + b.bw_hz / 2 <= 1.2e6 for b in labels)
    assert len(iq) == 2_400_000


def test_render_is_reproducible_and_labels_in_window():
    ems = [ElrsLink(cfo_hz=5e3), RfidReader(dwell_s=0.02), AmiMeter(), ZWaveNode()]
    a, la = render(ems, 0.05, fs=32e6, seed=9)
    b, lb = render(ems, 0.05, fs=32e6, seed=9)
    assert np.array_equal(a, b) and la == lb
    assert all(0 <= x.start_s < x.stop_s <= 0.05 for x in la)
    assert a.dtype == np.complex64


def test_labels_match_rendered_energy():
    fs = 32e6
    ems = [ElrsLink(), AmiMeter(mean_interval_s=0.01), RfidReader(dwell_s=0.03), LoRaWanNode(mean_interval_s=0.02)]
    iq, labels = render(ems, 0.1, fs=fs, seed=4, noise=False)
    mask = np.zeros(len(iq), bool)
    for b in labels:
        seg = slice(int(round(b.start_s * fs)), int(round(b.stop_s * fs)))
        mask[seg] = True
        assert np.count_nonzero(iq[seg] == 0) <= 1e-3 * (seg.stop - seg.start)  # no silent gaps in a label
    assert not np.any(iq[~mask])  # no energy outside labels


def test_lorawan_respects_400ms_dwell():
    labels = [b for b, _ in LoRaWanNode(mean_interval_s=0.05).bursts(60.0, np.random.default_rng(0))]
    assert max(b.stop_s - b.start_s for b in labels) <= 0.4
