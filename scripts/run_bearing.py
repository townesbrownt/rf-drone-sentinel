"""Bearing accuracy of one radio with two antennas (SIMULATION). Writes results/bearing.json.

About a minute. On a personal PC: uv run python scripts/health.py -- uv run python scripts/run_bearing.py
"""

import json
from pathlib import Path

import numpy as np

from sentinel.bearing import Path as Rays
from sentinel.bearing import bearing, observe, split
from sentinel.bench import pmap
from sentinel.sim import ElrsLink

TRIALS, SECONDS, CAL_DEG = 60, 4.0, 2.0


def trial(a):
    seed, dist, k_pilot, k_drone, hops = a
    rng = np.random.default_rng(seed)
    p = np.radians(rng.uniform(-60, 60))
    d0, rate = np.radians(rng.uniform(-60, 60)), np.radians(rng.uniform(-3, 3))  # up to 3 degrees a second
    looks = observe(ElrsLink("a", "lora200", seed=seed), (p, dist), lambda t: (d0 + rate * t, dist), SECONDS, rng,
                    Rays(k_pilot), Rays(k_drone), cal_error=np.radians(rng.normal(0, CAL_DEG)))
    if not hops:  # what a link that never hops would give: every burst on one channel
        f = looks[0].freq_hz
        only = [k for k in looks if k.freq_hz == f and k.role == "elrs_tx"]
        return dict(pilot=abs(np.degrees(bearing(only)[0] - p))) if only else {}
    handset, drone = split(looks, "lora200")
    out = dict(pilot=abs(np.degrees(bearing(handset)[0] - p)), found=drone is not None)
    if drone:
        mid = np.mean([k.t for k in drone])
        out |= dict(drone=abs(np.degrees(bearing(drone)[0] - d0 - rate * mid)), right=all(k.role == "elrs_rx" for k in drone))
    return out


def summary(rows):
    def pct(key):
        e = [r[key] for r in rows if key in r]
        return dict(n=len(e), median_deg=round(float(np.median(e)), 1), p90_deg=round(float(np.percentile(e, 90)), 1)) if e else None
    return dict(pilot=pct("pilot"), drone=pct("drone"), separated=sum(r.get("right", False) for r in rows),
                wrong=sum(r.get("found", False) and not r["right"] for r in rows), trials=len(rows))


CASES = {  # distance m, direct over reflected power for the pilot and the drone in dB, all hops
    "open field, 300 m": (300, 20, 20, True),
    "suburb, 300 m": (300, 6, 10, True),
    "suburb, 300 m, one channel only": (300, 6, 10, False),
    "suburb, 1 km": (1000, 6, 10, True),
    "suburb, 2 km": (2000, 6, 10, True),
    "heavy reflections, 300 m": (300, 0, 3, True),
}

if __name__ == "__main__":
    jobs = [(10_000 + n, *c) for c in CASES.values() for n in range(TRIALS)]
    rows = pmap(trial, jobs)
    out = {name: summary(rows[i * TRIALS : (i + 1) * TRIALS]) for i, name in enumerate(CASES)}
    out = dict(seconds=SECONDS, calibration_error_deg=CAL_DEG, mode="lora200", cases=out)
    Path("results/bearing.json").write_text(json.dumps(out, indent=2) + "\n")
    for k, v in out["cases"].items():
        print(k, v)
