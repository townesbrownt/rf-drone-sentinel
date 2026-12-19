"""Classifier metrics on the fixed benchmark scenes (sentinel.bench).

Trains gradient boosting on TRAIN_SEEDS, scores it, the rules and the packet-clock tracker on TEST_SEEDS. Writes
results/classification_metrics.json and docs/img/confusion.png.
Usage: uv run python scripts/health.py -- uv run python scripts/run_classification.py
"""

import json
import pathlib
import pickle

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.stats import chi2
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import confusion_matrix

from sentinel.bench import FREE_S, FREE_SEEDS, pmap, SCENE_S, TEST_S, TEST_SEEDS, TRAIN_SEEDS, scene_emitters
from sentinel.classify import CONTEXT_S, CLASSES, FEATURES, alerts, features, gated, rules, tracked, truth
from sentinel.dsp import channelize, detect
from sentinel.metrics import overlaps
from sentinel.sim import WIDEBAND, render

FS, FC = WIDEBAND["fs"], WIDEBAND["fc"]


def run_scene(seed, n_drones=None, dur_s=SCENE_S):
    """Cached in results/cache/ (gitignored): the DSP is deterministic, so reruns only redo classification."""
    path = pathlib.Path(f"results/cache/scene_{seed}_{n_drones}_{dur_s}.pkl")
    if path.exists():
        out = pickle.loads(path.read_bytes())
        out["x"] = features(out["dets"])  # features are cheap; recompute so feature changes need no DSP rerun
        return out
    path.parent.mkdir(parents=True, exist_ok=True)
    out = _run_scene(seed, n_drones, dur_s)
    path.write_bytes(pickle.dumps(out))
    return out


def run_scene_job(job):
    return run_scene(*job)


def _run_scene(seed, n_drones, dur_s):
    ems = scene_emitters(seed, n_drones)
    iq, labels = render(ems, dur_s, seed=seed, **WIDEBAND)
    dets = sorted(detect(channelize(iq), FS, FC), key=lambda d: d.start_s)
    return dict(seed=seed, dur_s=dur_s, n_drones=seed % 3 if n_drones is None else n_drones, labels=labels, dets=dets, x=features(dets), y=truth(dets, labels))


def false_alert_episodes(scene, pred):
    """Alert episodes in a drone-free scene; alerts closer than CONTEXT_S count as one episode."""
    al = alerts(scene["dets"], pred == "elrs")
    return sum(1 for i, t in enumerate(al) if i == 0 or t - al[i - 1] > CONTEXT_S)


def score(scenes, preds):
    """Drone-vs-other per detection, burst recall by drone count, and link-level alerts."""
    y = np.concatenate([s["y"] for s in scenes]) == "elrs"
    p = np.concatenate(preds) == "elrs"
    out = dict(detection_recall=float(p[y].mean()), detection_precision=float(y[p].mean()) if p.any() else None)
    for n in (1, 2):  # per labelled ELRS burst: recognised if any overlapping detection is classified elrs
        rec = [any(qq == "elrs" and overlaps(d, lab) for d, qq in zip(s["dets"], q))
               for s, q in zip(scenes, preds) if s["n_drones"] == n
               for lab in s["labels"] if lab.kind.startswith("elrs")]
        out[f"burst_recall_{n}_drone"] = float(np.mean(rec))
        out[f"elrs_bursts_{n}_drone"] = len(rec)
    ttfd, false_alerts, free_s = [], 0, 0.0
    for s, q in zip(scenes, preds):
        if s["n_drones"] == 0:
            free_s += s["dur_s"]
            false_alerts += false_alert_episodes(s, q)
        else:
            # time to first *correct* alert: only bursts that really are ELRS may trigger it
            al = alerts(s["dets"], (q == "elrs") & (s["y"] == "elrs"))
            t0 = min(lab.start_s for lab in s["labels"] if lab.kind.startswith("elrs"))
            ttfd.append(al[0] - t0 if al else None)
    found = [t for t in ttfd if t is not None]
    out.update(drone_scenes=len(ttfd), drone_scenes_alerted=len(found),
               ttfd_ms_min=float(np.min(found) * 1e3) if found else None,
               ttfd_ms_median=float(np.median(found) * 1e3) if found else None,
               ttfd_ms_max=float(np.max(found) * 1e3) if found else None,
               false_alert_episodes=false_alerts, drone_free_seconds=free_s)
    return out


def main():
    # (seed, n_drones): drone count cycles with the seed, except the drone-free set
    train = pmap(run_scene_job, [(s, None) for s in TRAIN_SEEDS])
    test = pmap(run_scene_job, [(s, None, TEST_S) for s in TEST_SEEDS], workers=6)
    free = pmap(run_scene_job, [(s, 0, FREE_S) for s in FREE_SEEDS], workers=4)
    xt = np.concatenate([s["x"] for s in train])
    yt = np.concatenate([s["y"] for s in train])
    gbm = HistGradientBoostingClassifier(max_iter=200, random_state=0).fit(xt, yt)
    gbm_preds = [gbm.predict(sc["x"]) if len(sc["x"]) else np.array([], str) for sc in test]
    res_rules = score(test, [rules(sc["x"]) for sc in test])
    res_gbm = score(test, gbm_preds)
    res_gated = score(test, [gated(q, sc["x"]) if len(q) else q for q, sc in zip(gbm_preds, test)])
    res_tracked = score(test, [tracked(sc["dets"]) for sc in test])
    gbm_fn = lambda x: gbm.predict(x) if len(x) else np.array([], str)  # noqa: E731
    for res, fn in ((res_rules, lambda sc: rules(sc["x"])), (res_gbm, lambda sc: gbm_fn(sc["x"])),
                    (res_gated, lambda sc: gated(gbm_fn(sc["x"]), sc["x"])), (res_tracked, lambda sc: tracked(sc["dets"]))):
        res["false_alert_episodes"] += sum(false_alert_episodes(sc, fn(sc)) for sc in free)
        res["drone_free_seconds"] += len(free) * FREE_S
        hours = res["drone_free_seconds"] / 3600
        res["false_alerts_per_hour"] = res["false_alert_episodes"] / hours
        res["false_alerts_per_hour_95ub"] = float(chi2.ppf(0.95, 2 * res["false_alert_episodes"] + 2) / 2 / hours)
    y = np.concatenate([sc["y"] for sc in test])
    cm = confusion_matrix(y, np.concatenate(gbm_preds), labels=CLASSES)
    res_gbm["confusion"] = cm.tolist()
    res_gbm["recall_by_class"] = {c: float(cm[i, i] / cm[i].sum()) if cm[i].sum() else None
                                  for i, c in enumerate(CLASSES)}
    res = dict(classes=CLASSES, features=FEATURES, train_scenes=len(train), test_scenes=len(test),
               scene_s=TEST_S, free_scenes=len(free), train_detections=len(yt), test_detections=len(y),
               test_labels=sum(len(sc["labels"]) for sc in test), rules=res_rules, gbm=res_gbm, gated=res_gated, tracked=res_tracked)
    with open("results/classification_metrics.json", "w") as f:
        json.dump(res, f, indent=1)
    fig, ax = plt.subplots(figsize=(6.5, 5.5))
    norm = cm / np.maximum(cm.sum(axis=1, keepdims=True), 1)
    ax.imshow(norm, cmap="Blues", vmin=0, vmax=1)
    for i in range(len(CLASSES)):
        for j in range(len(CLASSES)):
            ax.text(j, i, cm[i, j], ha="center", va="center", fontsize=8, color="white" if norm[i, j] > 0.5 else "black")
    ax.set(xticks=range(len(CLASSES)), yticks=range(len(CLASSES)), xticklabels=CLASSES, yticklabels=CLASSES,
           xlabel="Predicted", ylabel="True (overlapping label)",
           title=f"Gradient boosting, per detection ({len(test)} test scenes)")
    fig.savefig("docs/img/confusion.png", dpi=110, bbox_inches="tight")
    print(json.dumps({k: v for k, v in res.items() if k not in ("features", "classes")}, indent=1)
          .replace("\n", "\n"))

if __name__ == "__main__":
    main()
