"""Emitter models for the 902-928 MHz band. Parameters and sources: docs/verified-specs.md.

Each emitter's `bursts(duration_s, rng)` returns a list of (Burst label, waveform) pairs,
where waveform(fs, rng) gives unit-power complex baseband centred on the burst carrier.
Rendering (placement, SNR scaling, noise) is done by sentinel.sim.scene.
"""

from dataclasses import dataclass

import numpy as np
from scipy.ndimage import uniform_filter1d

from .waveforms import fsk_freq, lora_freq, lora_payload_len, to_iq


@dataclass
class Burst:
    emitter: str  # instance name, e.g. "elrs0"
    kind: str  # class label: elrs_tx, elrs_rx, lorawan, rfid, ami, zwave
    freq_hz: float  # true RF centre, carrier offset included
    start_s: float
    stop_s: float
    snr_db: float  # SNR inside bw_hz
    bw_hz: float
    channel: int = -1  # emitter's own channel index, -1 if not channelised


def _lora(sf, bw, toa_s):
    def wave(fs, rng):
        payload = rng.integers(0, 2**sf, lora_payload_len(sf, bw, toa_s))
        return to_iq(lora_freq(sf, bw, fs, payload), fs)

    return wave


def _fsk(n_bits, bitrate, dev, bt=None):
    def wave(fs, rng):
        return to_iq(fsk_freq(rng.integers(0, 2, n_bits), bitrate, dev, fs, bt), fs)

    return wave


def _poisson_times(duration_s, mean_interval_s, rng):
    t, out = rng.exponential(mean_interval_s), []
    while t < duration_s:
        out.append(t)
        t += rng.exponential(mean_interval_s)
    return out


# ExpressLRS air rates (src/src/common.cpp @593b24aa). interval/toa in seconds; hop = packets per hop.
# shortcut: 8-channel and DVDA variants left out; they reuse these waveforms with different cadence.
ELRS_MODES = {
    "lora250": dict(mod="lora", sf=5, interval=4e-3, hop=4, toa=3.216e-3, tlm=64),  # LR1121 only
    "lora200": dict(mod="lora", sf=6, interval=5e-3, hop=4, toa=4.38e-3, tlm=64),
    "lora100": dict(mod="lora", sf=7, interval=10e-3, hop=4, toa=8.77e-3, tlm=32),
    "lora50": dict(mod="lora", sf=8, interval=20e-3, hop=4, toa=18.56e-3, tlm=16),
    "lora25": dict(mod="lora", sf=9, interval=40e-3, hop=2, toa=29.95e-3, tlm=8),
    "fsk1000": dict(mod="gfsk", interval=1e-3, hop=2, toa=0.658e-3, tlm=128),  # LR1121 only, 300 kbps
}
ELRS_N_CH, ELRS_F0, ELRS_STEP, ELRS_SYNC_CH = 40, 903.5e6, 0.6e6, 20


@dataclass
class ElrsLink:
    """ExpressLRS FCC915 control link: TX on the ground plus telemetry replies from the drone's RX."""

    name: str = "elrs0"
    mode: str = "lora200"
    snr_db: float = 10.0
    rx_snr_db: float | None = None  # telemetry from the drone; default 6 dB below TX
    cfo_hz: float = 0.0
    seed: int = 0  # stands in for the binding phrase
    clock_ppm: float = 0.0  # packet clock error seen by the receiver (transmitter plus receiver crystal)
    jitter_s: float = 0.0  # RMS error of each packet's start time
    loss: float = 0.0  # fraction of packets never heard (blocked, or not sent)

    def hop_sequence(self):
        """240 hops: 6 blocks of 40, each a permutation with the sync channel first (FHSS.cpp).

        Uses NumPy's PRNG, not ELRS's: we model the structure, never a real link's sequence.
        """
        rng = np.random.default_rng(self.seed)
        others = np.array([c for c in range(ELRS_N_CH) if c != ELRS_SYNC_CH])
        return np.concatenate([np.r_[ELRS_SYNC_CH, rng.permutation(others)] for _ in range(6)])

    def bursts(self, duration_s, rng):
        m = ELRS_MODES[self.mode]
        seq = self.hop_sequence()
        rx_snr = self.snr_db - 6 if self.rx_snr_db is None else self.rx_snr_db
        if m["mod"] == "lora":
            wave, bw = _lora(m["sf"], 500e3, m["toa"]), 500e3
        else:  # 300 kbps GFSK, 100 kHz deviation; BT=0.5 assumed (radio setting not in the rate table)
            wave, bw = _fsk(int(m["toa"] * 300e3), 300e3, 100e3, bt=0.5), 500e3  # Carson: 2*100k + 300k
        out, t0 = [], rng.uniform(0, m["interval"])
        for i in range(int((duration_s - t0) / m["interval"]) + 1):
            t = t0 + i * m["interval"] * (1 + self.clock_ppm * 1e-6)
            if self.jitter_s:
                t = max(0.0, t + rng.normal(0, self.jitter_s))
            if self.loss and rng.random() < self.loss:
                continue
            ch = int(seq[(i // m["hop"]) % len(seq)])
            tlm = i % m["tlm"] == m["tlm"] - 1
            f = ELRS_F0 + ch * ELRS_STEP + self.cfo_hz
            out.append((Burst(self.name, "elrs_rx" if tlm else "elrs_tx", f, t, t + m["toa"],
                              rx_snr if tlm else self.snr_db, bw, ch), wave))
        return out


@dataclass
class LoRaWanNode:
    """US915 uplinks: random 125 kHz channel (902.3 + 0.2k MHz), random SF7-10, sparse."""

    name: str = "lorawan0"
    snr_db: float = 10.0
    mean_interval_s: float = 1.0
    cfo_hz: float = 0.0

    def bursts(self, duration_s, rng):
        out = []
        for t in _poisson_times(duration_s, self.mean_interval_s, rng):
            ch, sf = int(rng.integers(64)), int(rng.integers(7, 11))
            sym_s = 2**sf / 125e3
            max_payload = min(40, int(0.4 / sym_s - 12.25))  # 400 ms dwell limit (US915)
            toa = (8 + 4.25 + int(rng.integers(20, max_payload + 1))) * sym_s
            out.append((Burst(self.name, "lorawan", 902.3e6 + 0.2e6 * ch + self.cfo_hz, t, t + toa,
                              self.snr_db, 125e3, ch), _lora(sf, 125e3, toa)))
        return out


@dataclass
class LoRaWanGateway:
    """US915 downlinks: 500 kHz LoRa on 923.3 + 0.6k MHz, the same width and channel spacing as ExpressLRS.

    Random times; SF and length ranges are assumptions. The hardest legitimate look-alike in the band.
    """

    name: str = "gateway0"
    snr_db: float = 10.0
    mean_interval_s: float = 0.1
    cfo_hz: float = 0.0

    def bursts(self, duration_s, rng):
        out = []
        for t in _poisson_times(duration_s, self.mean_interval_s, rng):
            ch, sf = int(rng.integers(8)), int(rng.integers(7, 11))
            toa = (8 + 4.25 + int(rng.integers(13, 41))) * 2**sf / 500e3
            out.append((Burst(self.name, "lorawan", 923.3e6 + 0.6e6 * ch + self.cfo_hz, t, t + toa,
                              self.snr_db, 500e3, ch), _lora(sf, 500e3, toa)))
        return out


@dataclass
class RfidReader:
    """EPC Gen2 reader: 50 x 500 kHz channels from 902.75 MHz, long dwell, near-continuous carrier.

    Waveform: 1 ms of ASK reader commands (Tari 25 us, 90% depth) then 3 ms of CW for tag replies.
    shortcut: PIE symbol shapes and tag backscatter not modelled; fine for energy detection, revisit for RFID-specific features.
    """

    name: str = "rfid0"
    snr_db: float = 10.0
    dwell_s: float = 0.4
    cfo_hz: float = 0.0
    seed: int = 1

    def bursts(self, duration_s, rng):
        order = np.random.default_rng(self.seed).permutation(50)

        def wave(fs, rng, n):
            env = np.ones(n)
            cycle, cmd, tari = int(4e-3 * fs), int(1e-3 * fs), max(1, int(25e-6 * fs))
            for c0 in range(0, n, cycle):
                bits = rng.integers(0, 2, cmd // tari + 1)
                env[c0 : c0 + cmd] = np.repeat(np.where(bits, 1.0, 0.1), tari)[: len(env[c0 : c0 + cmd])]
            k = max(1, tari // 4)  # soften edges so the spectrum stays inside the channel
            env = uniform_filter1d(env, k)  # O(n) moving average
            return (env / np.sqrt(np.mean(env**2))).astype(np.complex64)

        out, t, i = [], 0.0, 0
        while t < duration_s:
            ch = int(order[i % 50])
            stop = min(t + self.dwell_s, duration_s)
            out.append((Burst(self.name, "rfid", 902.75e6 + 0.5e6 * ch + self.cfo_hz, t, stop, self.snr_db,
                              500e3, ch), lambda fs, rng, d=stop - t: wave(fs, rng, int(round(d * fs)))))
            t, i = t + self.dwell_s, i + 1
        return out


@dataclass
class AmiMeter:
    """Smart meter mesh node: 2-FSK 50 kbps (mod index 1) on a 400 kHz grid, short random bursts.

    Grid start (902.4 MHz) and burst lengths are assumptions: hop count and dwell are unverified (verified-specs.md 3).
    """

    name: str = "ami0"
    snr_db: float = 10.0
    mean_interval_s: float = 0.5
    cfo_hz: float = 0.0

    def bursts(self, duration_s, rng):
        out = []
        for t in _poisson_times(duration_s, self.mean_interval_s, rng):
            ch, dur = int(rng.integers(63)), float(rng.uniform(5e-3, 30e-3))
            out.append((Burst(self.name, "ami", 902.4e6 + 0.4e6 * ch + self.cfo_hz, t, t + dur, self.snr_db,
                              100e3, ch), _fsk(int(dur * 50e3), 50e3, 25e3)))
        return out


@dataclass
class ZWaveNode:
    """Z-Wave: fixed 908.4 or 916.0 MHz, 40 kbps FSK (20 kHz deviation), short bursts. Not a hopper."""

    name: str = "zwave0"
    snr_db: float = 10.0
    mean_interval_s: float = 1.0
    cfo_hz: float = 0.0

    def bursts(self, duration_s, rng):
        out = []
        for t in _poisson_times(duration_s, self.mean_interval_s, rng):
            f, dur = (908.4e6, 916.0e6)[int(rng.integers(2))], float(rng.uniform(2e-3, 15e-3))
            out.append((Burst(self.name, "zwave", f + self.cfo_hz, t, t + dur, self.snr_db, 80e3),
                        _fsk(int(dur * 40e3), 40e3, 20e3)))
        return out
