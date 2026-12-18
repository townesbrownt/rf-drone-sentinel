"""Time each pipeline stage on fixed benchmark scenes and report the real-time factor.

Real-time factor = seconds of 32 MS/s spectrum per second of compute (1.0 = keeps up live).
Usage: uv run python scripts/health.py -- uv run python scripts/bench_speed.py [--gpu] [--json results/speed.json]
--gpu also times the detection chain on an NVIDIA GPU (needs `uv sync --extra gpu`), counting the copy
of the capture to the GPU, as a live receiver would pay it.
"""

import json
import sys
import time

from sentinel.bench import SCENE_S, scene_emitters
from sentinel.classify import features
from sentinel.dsp import channelize, detect
from sentinel.fixed import FxConfig, channelize_fx, quantize_input
from sentinel.sim import WIDEBAND, render

SEEDS = (101, 102, 202)  # 1 drone, 2 drones, drone-free


def main():
    t = dict(render=0.0, channelize=0.0, detect=0.0, features=0.0, channelize_fx=0.0)
    for seed in SEEDS:
        t0 = time.perf_counter()
        iq, _ = render(scene_emitters(seed), SCENE_S, seed=seed, **WIDEBAND)
        t1 = time.perf_counter()
        y = channelize(iq)
        t2 = time.perf_counter()
        dets = sorted(detect(y, WIDEBAND["fs"], WIDEBAND["fc"]), key=lambda d: d.start_s)
        t3 = time.perf_counter()
        features(dets)
        t4 = time.perf_counter()
        channelize_fx(*quantize_input(iq, FxConfig()), FxConfig())
        t5 = time.perf_counter()
        for k, a, b in zip(t, (t0, t1, t2, t3, t4), (t1, t2, t3, t4, t5)):
            t[k] += b - a
        if "--gpu" in sys.argv:
            import cupy

            detect(channelize(cupy.asarray(iq)), WIDEBAND["fs"], WIDEBAND["fc"])  # warm-up: kernel compile, FFT plan
            sync = cupy.cuda.Device().synchronize
            sync()
            t5 = time.perf_counter()
            yg = channelize(cupy.asarray(iq))
            sync()
            t6 = time.perf_counter()
            gdets = detect(yg, WIDEBAND["fs"], WIDEBAND["fc"])
            t7 = time.perf_counter()
            assert len(gdets) == len(dets), "GPU and CPU must find the same bursts"
            t["gpu_channelize"] = t.get("gpu_channelize", 0.0) + t6 - t5
            t["gpu_detect"] = t.get("gpu_detect", 0.0) + t7 - t6
    spectrum_s = SCENE_S * len(SEEDS)
    res = {k: round(v / len(SEEDS), 4) for k, v in t.items()}  # seconds per 0.5 s scene
    res["detect_chain_rtf"] = round(spectrum_s / (t["channelize"] + t["detect"] + t["features"]), 3)
    if "gpu_detect" in t:
        res["gpu_detect_chain_rtf"] = round(spectrum_s / (t["gpu_channelize"] + t["gpu_detect"] + t["features"]), 3)
    for k, v in res.items():
        print(f"{k:>18}: {v}")
    if "--json" in sys.argv:
        json.dump(res, open(sys.argv[sys.argv.index("--json") + 1], "w"), indent=2)


if __name__ == "__main__":
    main()
