"""TDOA localization metrics (SIMULATION): how well do several receive-only sensors locate each
drone and its pilot, and how does that depend on sensor count, clock sync and range?

Writes results/localization.json and docs/img/locate.png. Deterministic (fixed seeds), about 2-3
minutes on 8 worker processes. On a personal PC: uv run python scripts/health.py -- uv run python scripts/run_localization.py
"""

import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Ellipse

from theme import MONO, PAPER, SERIES, caption, use_paper
from sentinel.bench import pmap
from sentinel.locate import (Link, Loop, Pilot, benchmark, ellipse, horizontal_errors, inside_95,
                             ring_sensors, simulate_fixes, track, track_truth)
from sentinel.sim import ElrsLink

BASE_S, SWEEP_S = 20.0, 4.0
JITTERS_NS = [0, 10, 20, 50, 100]
SENSOR_COUNTS = [4, 5, 6, 8]
PILOT_RANGES_M = [0, 1000, 2000, 2500, 3000]
NLOS_NS = [0, 30, 100]


def stats(e):
    if not len(e):
        return dict(n=0)
    return dict(n=int(len(e)), median_m=round(float(np.median(e)), 1), p90_m=round(float(np.percentile(e, 90)), 1))


def baseline(_):
    sensors, links = benchmark()
    fixes = simulate_fixes(links, sensors, BASE_S, seed=1)
    tracks = track(fixes)
    out = dict(seconds=BASE_S, sensors=len(sensors), clock_jitter_ns=20, links=[], tracks=[])
    for link in links:
        mine = [f for f in fixes if f.truth_link == link.elrs.name]
        row = dict(name=link.elrs.name, mode=link.elrs.mode)
        for role in ("pilot", "drone"):
            sub = [f for f in mine if f.truth_role == role]
            row[role] = stats(horizontal_errors(sub)) | dict(inside_95=round(inside_95(sub), 3))
        out["links"].append(row)
    by_id = {tr.id: tr for tr in tracks}
    for tr in tracks:
        link, role = track_truth(tr)
        truth = next(lk for lk in links if lk.elrs.name == link)
        src = truth.drone if role == "drone" else truth.pilot
        h = np.array(tr.hist)
        err = np.hypot(*(h[:, 1:3] - src.at(h[:, 0])[:, :2]).T)
        partner = by_id.get(tr.partner)
        out["tracks"].append(dict(
            true_link=link, true_role=role, labelled_role=tr.role, fixes=len(tr.fixes),
            paired_with_own_link=bool(partner is not None and track_truth(partner)[0] == link),
            filtered_error=stats(err), final_error_m=round(float(err[-1]), 1)))
    return out, fixes, tracks, sensors, links


def one_link(n_sensors=5, jitter_ns=20.0, pilot_xy=(-400.0, 300.0), nlos_ns=0.0, seed=1):
    sensors = ring_sensors(n_sensors, bias_ns=5.0)
    link = Link(ElrsLink("elrs0", "lora200", seed=11), Pilot(np.array([*pilot_xy, 1.5])),
                Loop(np.array([300.0, -200.0]), 600.0, 80.0, 15.0))
    fixes = simulate_fixes([link], sensors, SWEEP_S, clock_jitter_ns=jitter_ns, p_recognised=1.0,
                           nlos_ns=nlos_ns, seed=seed)
    sent = sum(b.kind == "elrs_tx" for b, _ in link.elrs.bursts(SWEEP_S, np.random.default_rng(seed)))
    return fixes, sent


def sweep_job(job):
    kind, value = job
    if kind == "jitter":
        fixes, sent = one_link(jitter_ns=value)
    elif kind == "sensors":
        fixes, sent = one_link(n_sensors=value)
    elif kind == "nlos":
        fixes, sent = one_link(nlos_ns=value)
    else:  # pilot walks out along one bearing; the drone keeps flying its loop near the centre
        fixes, sent = one_link(pilot_xy=(value * np.cos(2.4), value * np.sin(2.4)))
    row = {kind: value}
    for role in ("pilot",) if kind == "range" else ("pilot", "drone"):
        row[role] = stats(horizontal_errors(fixes, role))
    if kind == "range":
        row["pilot_bursts_located"] = round(row["pilot"].get("n", 0) / sent, 3)
    return row


def plot(fixes, tracks, sensors, links, path):
    use_paper()
    ink = PAPER["ink"]
    fig, ax = plt.subplots(figsize=(10, 7.4))
    S = np.array([s.pos for s in sensors])
    ax.scatter(S[:, 0], S[:, 1], marker="^", s=90, c=ink, zorder=5, label="Sensor (receive only)")
    for s in sensors:
        ax.annotate(s.name, s.pos[:2], textcoords="offset points", xytext=(6, 6), fontsize=9, family=MONO)
    t = np.linspace(0, BASE_S, 400)
    colors = {"elrs0": SERIES[0], "elrs1": SERIES[4]}  # copper and blue: fixed theme order, CVD-checked on paper
    for lk in links:
        c = colors[lk.elrs.name]
        ax.plot(*lk.drone.at(t)[:, :2].T, c=c, lw=1, alpha=0.45, ls="--")
        ax.scatter(*lk.pilot.pos[:2], marker="*", s=220, facecolors="none", edgecolors=c, lw=1.5, zorder=6)
    for f in fixes:
        if f.truth_role == "drone":
            ax.scatter(*f.pos[:2], s=6, c=colors[f.truth_link], alpha=0.5, lw=0)
    for tr in tracks:
        link, _ = track_truth(tr)
        c = colors[link]
        h = np.array(tr.hist)
        if tr.role == "drone":
            ax.plot(h[:, 1], h[:, 2], c=c, lw=1.8)
        else:
            a, b, ang = ellipse(tr.P[:2, :2])
            ax.add_patch(Ellipse(tr.x[:2], 2 * a, 2 * b, angle=np.degrees(ang), fc=c, ec=c, alpha=0.3))
            ax.scatter(*tr.x[:2], marker="+", s=120, c=c, zorder=7)
    ax.plot([], [], c=ink, ls="--", lw=1, alpha=0.45, label="True drone path")
    ax.plot([], [], c=ink, lw=1.8, label="Estimated drone track")
    ax.scatter([], [], s=12, c=PAPER["muted"], label="Single-burst drone fix")
    ax.scatter([], [], marker="*", s=160, facecolors="none", edgecolors=ink, label="True pilot")
    ax.scatter([], [], marker="+", s=120, c=ink, label="Estimated pilot")
    ax.plot([], [], c=SERIES[0], lw=4, label="Link 1")
    ax.plot([], [], c=SERIES[4], lw=4, label="Link 2")
    ax.set_aspect("equal")
    ax.set_xlabel("East (m)")
    ax.set_ylabel("North (m)")
    ax.set_title(f"SIMULATION: TDOA fixes from {len(sensors)} sensors, two ExpressLRS links, {BASE_S:.0f} s")
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1.0))
    caption(ax, "FIG. 6  ·  SIMULATION")
    fig.tight_layout()
    fig.savefig(path)


def main():
    jobs = [("jitter", j) for j in JITTERS_NS] + [("sensors", n) for n in SENSOR_COUNTS] + \
           [("range", r) for r in PILOT_RANGES_M] + [("nlos", v) for v in NLOS_NS]
    rows = pmap(sweep_job, jobs)
    base, fixes, tracks, sensors, links = baseline(None)
    out = dict(
        note="SIMULATION. Positions, propagation, receiver noise and clock errors are all modelled; no real captures.",
        baseline=base,
        vs_clock_jitter=[r for r in rows if "jitter" in r],
        vs_sensor_count=[r for r in rows if "sensors" in r],
        vs_pilot_range=[r for r in rows if "range" in r],
        vs_nlos_excess_delay=[r for r in rows if "nlos" in r],
    )
    with open("results/localization.json", "w") as fh:
        json.dump(out, fh, indent=1)
    plot(fixes, tracks, sensors, links, "docs/img/locate.png")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
