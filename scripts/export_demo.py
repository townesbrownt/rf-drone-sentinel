"""Export one demo scene for the web page (docs/index.html): a waterfall image plus every detection with its
class, the drone/not-drone decision, link alerts and the ground truth. Everything comes from the real pipeline:
simulator -> channelizer -> CFAR -> packet-clock tracker. Gradient boosting only names the non-drone bursts.

Usage: uv run python scripts/health.py -- uv run python scripts/export_demo.py
"""

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image
from sklearn.ensemble import HistGradientBoostingClassifier

from run_classification import run_scene_job
from sentinel.bench import TRAIN_SEEDS, pmap, scene_emitters
from sentinel.classify import (BW_HZ, CLOCK_TOL_S, CONTEXT_S, MIN_EVIDENCE, TOA_TOL_S, alerts, clock_evidence, decided,
                               features, tracked, truth)
from sentinel.dsp import N_CH, TAPS, channelize, detect
from sentinel.sim import ELRS_MODES, WIDEBAND, render
from theme import WATERFALL

FS, FC = WIDEBAND["fs"], WIDEBAND["fc"]
SEED, DUR_S = 500, 1.0  # a scene in no train/test set: two drones among all the confusers
AVG, ROW_FRAMES = 8, 16  # detector's 8-sample power average; 16 of those per image row (~1 ms)
OUT = Path("docs/demo")


def save_indexed(rgb, path):
    """A lossless PNG with a colour table: the waterfall has under 256 colours, so this is less than half the size."""
    colours, index = np.unique(rgb.reshape(-1, 3), axis=0, return_inverse=True)
    im = Image.fromarray(index.reshape(rgb.shape[:2]).astype(np.uint8))
    im.putpalette(colours.tobytes())
    im.save(path, optimize=True)


def explain(meta):
    """Add the reason for each decision, so the page can show it without a second copy of the statistics: the packet
    clock tested, how many earlier bursts sit on it, and the evidence (-log10 of the odds of that by chance).
    Works from the rounded values in the file. The page's dial counts the same bursts (tests/test_site.py)."""
    dets = [SimpleNamespace(start_s=d["t0"], stop_s=d["t1"], freq_hz=d["f"], bw_hz=d["bw"]) for d in meta["detections"]]
    c = clock_evidence(dets)
    if [k == "elrs" for k in decided(c)] != [d["drone"] for d in meta["detections"]]:
        raise ValueError("Rounding the times changed a decision")
    modes = list(ELRS_MODES)
    for d, (evidence, channels, mode, hits, tested) in zip(meta["detections"], c):
        d["clock"] = [modes[int(mode)], int(hits), int(tested), int(channels), round(float(evidence), 1)] if mode >= 0 else None
    meta["clock_rule"] = dict(
        tol_s=CLOCK_TOL_S, toa_tol_s=TOA_TOL_S, bw_hz=BW_HZ, context_s=CONTEXT_S, min_evidence=MIN_EVIDENCE,
        modes={k: dict(interval=m["interval"], toa=m["toa"]) for k, m in ELRS_MODES.items()})
    return meta


def main():
    train = pmap(run_scene_job, [(s, None) for s in TRAIN_SEEDS])
    gbm = HistGradientBoostingClassifier(max_iter=200, random_state=0).fit(
        np.concatenate([s["x"] for s in train]), np.concatenate([s["y"] for s in train]))

    iq, labels = render(scene_emitters(SEED, n_drones=2), DUR_S, seed=SEED, **WIDEBAND)
    y = channelize(iq)
    del iq
    dets = sorted(detect(y, FS, FC), key=lambda d: d.start_s)
    x = features(dets)
    cls = gbm.predict(x)
    drone = tracked(dets) == "elrs"
    al = alerts(dets, drone)

    # Waterfall: peak of the detector's averaged power in each ~1 ms row, in dB over the median noise.
    p = (np.abs(y[: len(y) // AVG * AVG]) ** 2).reshape(-1, AVG, N_CH).mean(axis=1)
    p = p[: len(p) // ROW_FRAMES * ROW_FRAMES].reshape(-1, ROW_FRAMES, N_CH).max(axis=1)
    db = 10 * np.log10(p / np.median(p))
    OUT.mkdir(parents=True, exist_ok=True)
    save_indexed(WATERFALL(np.clip(db / 30, 0, 1), bytes=True)[..., :3], OUT / "waterfall.png")

    frame_s = AVG * N_CH / FS
    meta = dict(
        seed=SEED, duration_s=DUR_S, fs=FS, fc=FC, f_lo=FC - FS / 2, f_hi=FC + FS / 2, rows=len(db),
        row_s=ROW_FRAMES * frame_s, t0_s=(TAPS - 1) / 2 * N_CH / FS,  # PFB group delay, as in detect()
        db_full_scale=30, alerts=[round(t, 5) for t in al],
        detections=[dict(t0=round(d.start_s, 5), t1=round(d.stop_s, 5), f=d.freq_hz, bw=d.bw_hz, snr=round(d.snr_db, 1),
                         cls=str(c), drone=bool(k), truth=str(tr))
                    for d, c, k, tr in zip(dets, cls, drone, truth(dets, labels))],
        truth=[dict(t0=round(b.start_s, 5), t1=round(b.stop_s, 5), f=b.freq_hz, bw=b.bw_hz, kind=b.kind) for b in labels])
    (OUT / "scene.json").write_text(json.dumps(explain(meta), separators=(",", ":")))
    n_true = sum(b.kind.startswith("elrs") for b in labels)
    print(f"{len(dets)} detections, {int(drone.sum())} called drone, {n_true} true ELRS bursts, "
          f"first alert {al[0] * 1e3:.0f} ms" if al else "no alert")


if __name__ == "__main__":
    main()
