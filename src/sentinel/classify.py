"""Hop-pattern features and burst classifiers (rules baseline and gradient boosting).

Features are causal: each detection only looks at detections that started before it, within
CONTEXT_S. So a classification is available as soon as the burst ends, and time-to-first-detection
is honest.
"""

import numpy as np

from .metrics import overlaps

CONTEXT_S = 0.25  # long enough for 3 hops of the slowest ELRS mode (25 Hz, 80 ms dwell)
CLASSES = ["elrs", "lorawan", "rfid", "ami", "zwave", "noise"]
FEATURES = ["dur_ms", "bw_khz", "sweep", "snr_db", "n_similar", "n_channels", "same_freq_frac",
            "cadence_score", "near_zwave", "clock_count"]
ZWAVE_HZ = (908.4e6, 916.0e6)  # fixed Z-Wave channels (verified-specs.md 3)


def features(dets):
    """Return an (N, len(FEATURES)) array. dets must be sorted by start time."""
    starts = np.array([d.start_s for d in dets])
    dur = np.array([d.stop_s - d.start_s for d in dets])
    bw = np.array([d.bw_hz for d in dets])
    f = np.array([d.freq_hz for d in dets])
    stops = starts + dur
    out = np.zeros((len(dets), len(FEATURES)))
    for i, d in enumerate(dets):
        lo = np.searchsorted(starts, d.start_s - CONTEXT_S)
        j = np.arange(lo, i + 1)
        j = j[stops[j] <= stops[i]]  # causal: only bursts already finished when this one ends
        # "similar" = same bandwidth class and duration within +/-40%: candidates from the same emitter
        sim = j[(np.abs(bw[j] - bw[i]) <= 125e3) & (np.abs(dur[j] / dur[i] - 1) <= 0.4)]
        t = starts[sim]
        cadence = 0.0
        if len(t) >= 4:
            iv = np.diff(t)
            base = np.median(iv)
            if base > 0:
                r = iv / base
                cadence = float(np.mean(np.abs(r - np.round(r)) < 0.1))  # regular clock -> intervals near multiples
        # Packet clock seen from this burst: P = gap to the latest similar burst on the same channel
        # (ELRS sends 2-4 packets per hop). Count similar bursts sitting on multiples of P. Works when two
        # drones interleave, unlike cadence_score, because each burst checks only against its own clock.
        clock = 0
        prev = sim[(sim != i) & (np.abs(f[sim] - f[i]) < 62.5e3)]
        if len(prev):
            per = starts[i] - starts[prev[-1]]
            if per > 0:
                r = (starts[i] - starts[sim[sim != i]]) / per
                clock = int(np.sum((r > 0.5) & (np.abs(r - np.round(r)) < 0.05)))
        out[i] = [dur[i] * 1e3, bw[i] / 1e3, d.sweep, d.snr_db, len(sim),
                  len(np.unique(np.round(f[sim] / 125e3))), float(np.mean(np.abs(f[sim] - f[i]) < 62.5e3)),
                  cadence, float(min(abs(f[i] - z) for z in ZWAVE_HZ) < 125e3), clock]
    return out


def truth(dets, labels):
    """Ground-truth class per detection: the kind of the overlapping label with the most time overlap."""
    y = []
    for d in dets:
        best, kind = 0.0, "noise"
        for lab in labels:
            if overlaps(d, lab):
                ov = min(d.stop_s, lab.stop_s) - max(d.start_s, lab.start_s)
                if ov >= best:
                    best, kind = ov, lab.kind.split("_")[0]  # elrs_tx / elrs_rx -> elrs
        y.append(kind)
    return np.array(y)


def rules(x):
    """Hand-written drone/not-drone baseline: wide, short, numerous, multi-channel, clock-regular bursts.

    Thresholds come from the specs (ELRS packets <= 30 ms, 500 kHz, fixed packet clock), not from tuning.
    Returns "elrs" or "other" per detection.
    """
    col = {n: x[:, k] for k, n in enumerate(FEATURES)}
    drone = ((col["bw_khz"] >= 375) & (col["dur_ms"] <= 35) & (col["n_similar"] >= 5)
             & (col["n_channels"] >= 3) & (col["cadence_score"] >= 0.6))
    return np.where(drone, "elrs", "other")


def alerts(dets, is_drone, window_s=CONTEXT_S, min_bursts=3, min_channels=2):
    """Link-level alert times: at least `min_bursts` drone-classified bursts on `min_channels` distinct
    channels within `window_s`. A single misclassified burst cannot raise an alert. Causal."""
    hits = [(d.stop_s, round(d.freq_hz / 125e3)) for d, k in zip(dets, is_drone) if k]
    hits.sort()
    out = []
    for i, (t, _) in enumerate(hits):
        recent = [c for tt, c in hits[: i + 1] if tt >= t - window_s]
        if len(recent) >= min_bursts and len(set(recent)) >= min_channels:
            out.append(t)
    return out


CADENCE_GATE, CLOCK_GATE = 0.5, 2  # chosen by 5-fold cross-validation on training scenes only (design log)


def gated(pred, x):
    """Learned prediction, but a burst only counts as a drone if its recent similar bursts keep a regular
    packet clock (cadence_score), or line up with its own clock when two drones interleave (clock_count). Smart-meter and LoRaWAN traffic is random-access, so it fails this physical test."""
    regular = ((x[:, FEATURES.index("cadence_score")] >= CADENCE_GATE)
               | (x[:, FEATURES.index("clock_count")] >= CLOCK_GATE))
    return np.where((np.asarray(pred) == "elrs") & regular, "elrs", "other")
