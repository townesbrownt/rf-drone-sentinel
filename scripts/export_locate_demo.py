"""Export the TDOA map demo (SIMULATION) for docs/locate.html: sensors, true paths, every fix with its
95% ellipse, the hyperbolas behind each drone fix, and the tracks over time.

Same scenario and seed as scripts/run_localization.py's baseline, so the page shows the run the
README numbers come from. Writes docs/demo/locate.json. About 1 minute.
Usage: uv run python scripts/export_locate_demo.py
"""

import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from sentinel.locate import benchmark, ellipse, simulate_fixes, track, track_truth

DUR = 20.0
GRID = np.arange(-2500.0, 2501.0, 10.0)


def hyperbolas(fix, S):
    """Polylines (rounded metres) of each measured range difference, in the plane z = fix altitude."""
    used = [S[i] for i in fix.used]
    E, N = np.meshgrid(GRID, GRID)
    P = np.stack([E, N, np.full_like(E, fix.pos[2])], -1)
    r = [np.linalg.norm(P - s, axis=-1) for s in used]
    out = []
    fig, ax = plt.subplots()
    for k in range(len(used)):
        if k == fix.ref:
            continue
        cs = ax.contour(E, N, r[k] - r[fix.ref] - fix.range_diff_m[k], levels=[0.0])
        for seg in cs.allsegs[0]:
            seg = np.r_[seg[:: max(1, len(seg) // 30)], seg[-1:]]
            out.append(np.round(seg).astype(int).tolist())
    plt.close(fig)
    return out


def main():
    sensors, links = benchmark()
    S = np.array([s.pos for s in sensors])
    fixes = simulate_fixes(links, sensors, DUR, seed=1)
    tracks = track(fixes)
    t = np.arange(0, DUR + 1e-9, 0.1)
    out = dict(
        note="SIMULATION: simulated sensors, transmitters, propagation and noise. Not real data.",
        duration_s=DUR,
        sensors=[dict(name=s.name, e=round(float(s.pos[0]), 1), n=round(float(s.pos[1]), 1), h=float(s.pos[2]))
                 for s in sensors],
        links=[dict(name=lk.elrs.name, mode=lk.elrs.mode,
                    pilot=[round(float(v), 1) for v in lk.pilot.pos[:2]],
                    drone=np.round(lk.drone.at(t)[:, :2], 1).tolist(), alt_m=lk.drone.alt_m,
                    speed_mps=lk.drone.speed_mps) for lk in links],
        fix_fields=["t", "e", "n", "a95", "b95", "angle", "link", "is_drone"],
        fixes=[], hyperbolas={}, tracks=[])
    names = [lk.elrs.name for lk in links]
    for i, f in enumerate(fixes):
        a, b, ang = ellipse(f.cov[:2, :2])
        out["fixes"].append([round(f.t, 4), round(float(f.pos[0]), 1), round(float(f.pos[1]), 1), round(a, 1),
                             round(b, 1), round(ang, 2), names.index(f.truth_link), int(f.truth_role == "drone")])
        if f.truth_role == "drone":
            out["hyperbolas"][i] = hyperbolas(f, S)
    for tr in tracks:
        link, _ = track_truth(tr)
        hist = []
        for (tt, e, n), P in zip(tr.hist, tr.cov_hist):
            a, b, ang = ellipse(P)
            hist.append([round(tt, 4), round(e, 1), round(n, 1), round(a, 1), round(b, 1), round(ang, 3)])
        if tr.role == "pilot":  # a standing pilot's estimate changes slowly: keep ~10 points per second
            keep, last = [], -1.0
            for h in hist:
                if h[0] - last >= 0.1:
                    keep.append(h)
                    last = h[0]
            hist = keep + [hist[-1]]
        out["tracks"].append(dict(id=tr.id, role=tr.role, partner=tr.partner, link=names.index(link), hist=hist))
    with open("docs/demo/locate.json", "w") as fh:
        json.dump(out, fh, separators=(",", ":"))
    print(len(fixes), "fixes,", len(tracks), "tracks")


if __name__ == "__main__":
    main()
