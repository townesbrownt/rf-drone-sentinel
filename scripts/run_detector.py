"""Score the FPGA detector (sentinel.detect_fx, bit-exact with rtl/drone_detector.sv) against the floating-point
software detector, in clean scenes and under field-like conditions (sentinel.bench.field_scene).

Writes results/detector_metrics.json. Scenes are cached in results/cache/, so an interrupted run resumes: delete
results/cache/detector_* after changing either detector.
Usage: uv run python scripts/health.py -- uv run python scripts/run_detector.py
"""

import json
import pathlib
import pickle
from bisect import bisect_left

import numpy as np
from scipy.stats import chi2

from sentinel.bench import FIELD_FREE_SEEDS, FIELD_SEEDS, FREE_S, TEST_S, field_scene, pmap
from sentinel.classify import CONTEXT_S, alerts, tracked
from sentinel.detect_fx import FRAME_S, detect_fx, to_detections
from sentinel.dsp import channelize, detect
from sentinel.fixed import FxConfig, channelize_fx, quantize_input
from sentinel.metrics import overlaps
from sentinel.sim import WIDEBAND, render


def run_scene(job):
    """Detections, drone decisions and alert times from both detectors for one scene."""
    cond, seed, n_drones, dur = job
    path = pathlib.Path(f"results/cache/detector_{cond}_{seed}_{n_drones}_{dur}.pkl")
    if path.exists():
        return pickle.loads(path.read_bytes())
    path.parent.mkdir(parents=True, exist_ok=True)
    ems, multipath = field_scene(seed, n_drones, impair=()) if cond == "clean" else field_scene(seed, n_drones)
    iq, labels = render(ems, dur, seed=seed, multipath=multipath, **WIDEBAND)
    sw = sorted(detect(channelize(iq), WIDEBAND["fs"], WIDEBAND["fc"]), key=lambda d: d.start_s)
    drone = tracked(sw) == "elrs"
    cfg = FxConfig()
    bs, al, dropped = detect_fx(*channelize_fx(*quantize_input(iq, cfg), cfg))
    out = dict(dur=dur, labels=[b for b in labels if b.kind.startswith("elrs")], dropped=dropped,
               software=([d for d, k in zip(sw, drone) if k], alerts(sw, drone)),
               fpga=([d for d, b in zip(to_detections(bs), bs) if b.drone], [t * FRAME_S for t in al]))
    path.write_bytes(pickle.dumps(out))
    return out


def same_burst(d, lab):
    """A drone call is right if it covers the same time as a drone packet. Overlap alone would also credit a
    confuser's box that a packet happens to touch; majority-label scoring would blame a packet on top of one."""
    common = min(d.stop_s, lab.stop_s) - max(d.start_s, lab.start_s)
    return overlaps(d, lab) and common > 0.5 * max(d.stop_s - d.start_s, lab.stop_s - lab.start_s)


def match_calls(dets, labels):
    """Mark both sides of every match in one pass, including overlapping or out-of-order packets."""
    ok, hit = [False] * len(dets), [False] * len(labels)
    # End before start at ties: packets that only touch cannot pass the strict overlap test.
    edges = [(time, start, side, i)
             for side, items in enumerate((dets, labels))
             for i, item in enumerate(items) if item.start_s < item.stop_s
             for time, start in ((item.start_s, True), (item.stop_s, False))]
    active = [set(), set()]
    for _, start, side, i in sorted(edges):
        if not start:
            active[side].remove(i)
            continue
        for j in active[1 - side]:
            d, lab = (j, i) if side else (i, j)
            if same_burst(dets[d], labels[lab]):
                ok[d] = hit[lab] = True
        active[side].add(i)
    return ok, hit


def first_correct_alert(alert_times, ends):
    ends = sorted(ends)
    for t in alert_times:
        i = bisect_left(ends, t)
        if any(abs(t - e) < 4.5 * FRAME_S for e in ends[max(0, i - 1):i + 1]):
            return t
    return None


def score(scenes, name):
    right, recall, first, false_alerts, free_s = [], {1: [], 2: []}, [], 0, 0.0
    for s in scenes:
        dets, al = s[name]
        n = len({lab.emitter for lab in s["labels"]})
        if not n:
            false_alerts += sum(1 for i, t in enumerate(al) if i == 0 or t - al[i - 1] > CONTEXT_S)
            free_s += s["dur"]
        ok, hit = match_calls(dets, s["labels"])
        right += ok
        if n:
            recall[n] += hit
            # each detector's own alerts; one counts if a correct call raised it (reported within 4 frames of its end)
            ends = [d.stop_s for d, k in zip(dets, ok) if k]
            good = first_correct_alert(al, ends)
            first.append(good - s["labels"][0].start_s if good is not None else None)
    found = [t for t in first if t is not None]
    hours = free_s / 3600
    return dict(burst_recall_1_drone=float(np.mean(recall[1])), elrs_bursts_1_drone=len(recall[1]),
                burst_recall_2_drone=float(np.mean(recall[2])), elrs_bursts_2_drone=len(recall[2]),
                precision=float(np.mean(right)), drone_scenes=len(first), drone_scenes_alerted=len(found),
                ttfd_ms_median=float(np.median(found) * 1e3), ttfd_ms_max=float(np.max(found) * 1e3),
                false_alert_episodes=false_alerts, drone_free_seconds=free_s,
                false_alerts_per_hour_95ub=float(chi2.ppf(0.95, 2 * false_alerts + 2) / 2 / hours))


def main():
    res = dict(test_scenes=len(FIELD_SEEDS), scene_s=TEST_S, free_scenes=len(FIELD_FREE_SEEDS), free_s=FREE_S)
    for cond in ("clean", "field"):
        scenes = pmap(run_scene, [(cond, s, None, TEST_S) for s in FIELD_SEEDS], workers=5)
        if cond == "field":
            scenes += pmap(run_scene, [(cond, s, 0, FREE_S) for s in FIELD_FREE_SEEDS], workers=3)
        res[cond] = {k: score(scenes, k) for k in ("software", "fpga")}
        res[cond]["dropped_runs"] = sum(s["dropped"] for s in scenes)
        print(cond, json.dumps(res[cond], indent=1), flush=True)
    pathlib.Path("results/detector_metrics.json").write_text(json.dumps(res, indent=1) + "\n", newline="\n")


if __name__ == "__main__":
    main()
